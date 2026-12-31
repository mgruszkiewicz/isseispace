---
title: "Controlling TCL Android TV and Edifier BLE speakers from Home Assistant"
date: 2026-12-31T15:44:13+01:00
cover: images/2026-12-31-tcl/IMG_7504.jpeg
draft: false
tags: ['en', 'android']
---
Currently, my A/V setup consists of a ~shitty~ low-end TCL TV with Android, Xiaomi Mi Box as a set-top box, Nintendo Switch and Edifier speakers connected to the TV via optical output. When I want to just watch some movies, that's fine, i just need two remotes - the MiBox one (which also turns on and off the TV over CEC) and a remote for the speakers to turn them on. However, when i decide that i want to play on Switch, i need to grab the third remote - for the TV itself, to change input. Not super difficult, but i wondered if there is a way to combine some of these functions to one remote (ideally from the MiBox).

I know that there are existing solutions to this problem, like Logitech Harmony - and it would be ideal for that, however first i wanted to see if i cannot figure out something myself.

As the TCL TV is running Android TV and i already connected over ADB to it to debloat it before, i knew that i had access to it over the shell. The MiBox is running Google TV (newer version of Android TV), so it is very similar.

Initial goal which i set to myself:
1. Change brightness from phone / set up an automation to dim the screen at night and brighten it during the day
2. Be able to enable "audio-only" mode to not waste electricity on panel when only listening to music
3. Be able to switch the TV input from MiBox remote.
4. Optional: be able to change the speaker volume from the MiBox remote.


As i already have a (not very utilized) Home Assistant running in my home i decided to use it to trigger the automations.

Before we dive in I want to make a disclaimer - some of the findings were done using AI (like the decompilation).

## Controlling the speakers

My speakers are Edifier M90 - they are pretty nice speakers for their size. They have multiple source options: HDMI ARC, USB, Optical, AUX, Bluetooth. As I wrote before, the speakers are connected to the TV using optical cable - the TV sends the audio at a fixed volume, so i have to change it on the speakers, not on the TV.

The Edifier provides an additional, optional mobile application for the speakers - Edifier ConneX. It allows you to change various things from the app, like volume, EQ, inputs, sub out volume, multi-point bt connections and software update the speakers.

By looking at available Bluetooth BLE devices on my computer i saw that they appeared sometimes in the device list, so that suggested to me, that the Bluetooth "remote control" and the audio input are separate and not related, so i thought if we could see what the application is doing in reality and maybe use an ESP32 to emulate it.

Thankfully, by looking online, i found that someone had already done the reverse engineering for us and even built a ready to go Home Assistant integration - https://github.com/kralonur/edifier-speakers-ble

![screenshot of the kralonur/edifier-speakers-ble github repository](images/2026-12-31-tcl/github-edifier.png)

My Home Assistant instance is running in a podman container and that machine doesn't have a bluetooth interface, but i already had an ESP32 running ESPHome as a bridge for a Xiaomi Thermometer, so i decided to use it as a bluetooth proxy. To do that, you just need to add

```yaml
bluetooth_proxy:
  active: true
```

to the ESPHome configuration, rebuild it, and flash it. The ESP32 also needs to be added to Home Assistant using the ESPHome integration (mine already was) and be somewhere in the bluetooth range of the speakers. My ESP32 is in a separate network for IoT devices, so Home Assistant needs to have access to it on port 6053.

After that, i added the `edifier-speakers-ble` repo to my HASS instance in the settings -> Marketplace -> Add from link, then find it in the list and install. After installing that integration, i opened it and it found my speakers right away, but all of the controls were unavailable. In the Home Assistant logs i found this:

```
Error fetching Edifier BLE data: Unable to read Edifier speaker: Unexpected volume response
```

It turns out that my speakers had an old firmware (1.3.1), where the maximum volume is 30, and the integration expects it to be 50. I updated the speakers to 1.5.1 in the ConneX app, closed the app, clicked "Force connect" in Home Assistant and after a couple of seconds i was able to control most of the settings that were available through the app on phone.

If it still doesn't connect, check if the ConneX app is closed, as the speakers accept only one BLE connection at a time.

It also occurred to me - that it sounds like a security nightmare, that i can just connect to any pair of speakers like this (if someone is not already connected using the BLE) and change for example the volume. But let's just assume that everybody is nice, and there are no bad actors in the world :)

Sidenote: due to missing option in the TV settings - i was unable to set the TV to only output the sound through the optical output, without the built-in speakers. Not sure why the setting is missing on my TV, people on the internet report that it is possible on similar models, but apparently nobody expected that the optical output on that model will be used and it never got fixed *shrug*. My solution to that problem was plugging in old, broken headphones to the mini jack output of TV - that muted the built-in speakers but it was still playing over the optical output.
Oh - and i couldn't just set the volume to 0, as it would permanently show a 'muted' icon, so not ideal.

## Controlling the TV

As I mentioned, the TV has ADB enabled, and Home Assistant has a built-in [Android Debug Bridge](https://www.home-assistant.io/integrations/androidtv/) integration. You just enter the IP address of the TV, accept the prompt on the screen (remember to check "always allow"), and that's it.

![screenshot of the home assistant android adb bridge](images/2026-12-31-tcl/hass-android-adb.png)


By default there isn't much there, but the integration gives you the `androidtv.adb_command` action, which can run any shell command on the TV. So the only thing left was to find the right commands.

### Network

My TV is on a separate WiFi network for IoT devices, so I had to add a rule on my OpenWrt router which allows Home Assistant to connect to the TV on port 5555 (ADB), and a static DHCP lease, so the IP doesn't change.

While I was at it, I also blocked the internet access for the TV. The MiBox does all of the streaming, so the TV doesn't need it for anything:

```bash
uci set firewall.block_tv_wan=rule
uci set firewall.block_tv_wan.name='Block-TV-internet'
uci set firewall.block_tv_wan.src='iot'
uci set firewall.block_tv_wan.src_mac='<TV_MAC_ADDRESS>'
uci set firewall.block_tv_wan.dest='wan'
uci set firewall.block_tv_wan.proto='all'
uci set firewall.block_tv_wan.target='REJECT'
uci commit firewall
/etc/init.d/firewall reload
```

### Turning off the screen

The TV has an "audio only" option in the settings, which turns off the panel and keeps the sound playing. My first idea was to just open the settings and simulate the key presses with `input keyevent`, but that was a bad idea - the menu doesn't always open in the same place, and one of the attempts ended up on the store mode option.

So I decided to pull the settings app from the TV and see how it does that. The normal `adb pull` didn't work, but reading the file with `cat` did:

```
$ adb pull /vendor/app/SystemSettings/SystemSettings.apk
adb: error: failed to stat remote object '/vendor/app/SystemSettings/SystemSettings.apk': Permission denied

$ adb exec-out cat /vendor/app/SystemSettings/SystemSettings.apk > SystemSettings.apk
```

Then I decompiled it with jadx. It turns out that there is a service called `ShowWindowService`, which can open the audio only mode directly:

```bash
am startservice -n com.tcl.settings/.ShowWindowService \
  -a com.tcl.settings.SHOW_WINDOW --es Type AudioOnly
```

It shows a 10 second countdown, and then the screen goes dark and the power LED starts to pulse.

Turning the screen back on was a bit more tricky, as the TV ignores the key presses sent over ADB in that mode. However pressing the volume button on the MiBox remote wakes it up over CEC, so I don't need the TV remote for that.

### Brightness

I first tried to change the backlight by calling the TCL libraries from the shell, but SELinux blocks that. The Java part loads, but it needs a native library, which the `shell` user is not allowed to read:

```
avc: denied { read } for name="libcom_tcl_tv_jni.so" dev="mmcblk0p11" ino=942 scontext=u:r:shell:s0 tcontext=u:object_r:vendor_file:s0 tclass=file permissive=0
```

So every call ended up with an error like this:

```
java.lang.UnsatisfiedLinkError: No implementation found for int com.tcl.tosapi.atv.TvVideoApi.getVideoCfgInt_native(java.lang.String)
```

The settings app is allowed to do it though, and the same service can also change the picture settings:

```bash
am startservice -n com.tcl.settings/.ShowWindowService \
  -a com.tcl.settings.SHOW_WINDOW --es Type Settings \
  --es Catagory picture --es ITEM brightness \
  --es MOTION SET --es MOTION_VALUE 60
```

`MOTION_VALUE` is the brightness from 0 to 100. And yes, `Catagory` is not my typo, that's how it is called in the app :)

### Switching the inputs

HDMI inputs in Android TV can be opened like any other content, using `am start`. You need to know the ID of the input, which you can find in the output of `dumpsys tv_input`. It is quite long, but the interesting part looks like this:

```
1413744128: com.tcl.tvpassthrough/.TvPassThroughService/HW1413744128
1413744384: com.tcl.tvpassthrough/.TvPassThroughService/HW1413744384
```

On my TV, this one switches to HDMI 2:

```bash
am start -a android.intent.action.VIEW \
  -d content://android.media.tv/passthrough/com.tcl.tvpassthrough%2F.TvPassThroughService%2FHW1413744384
```

For HDMI 1 the ID is `HW1413744128`. Funnily enough, the TV also lists HDMI 3 and HDMI 4, even though it physically has only two ports. I guess that the firmware is shared between multiple models. I wonder if on the PCB there is empty space for the additional HDMI inputs.

### Putting it together in Home Assistant

Each command is a separate script in Home Assistant:

```yaml
tv_screen_off:
  alias: TV - screen off
  sequence:
    - action: androidtv.adb_command
      target:
        entity_id: media_player.tv
      data:
        command: >-
          am startservice -n com.tcl.settings/.ShowWindowService
          -a com.tcl.settings.SHOW_WINDOW --es Type AudioOnly

tv_brightness:
  alias: TV - brightness
  fields:
    level:
      description: 0-100
      example: "40"
  sequence:
    - action: androidtv.adb_command
      target:
        entity_id: media_player.tv
      data:
        command: >-
          am startservice -n com.tcl.settings/.ShowWindowService
          -a com.tcl.settings.SHOW_WINDOW --es Type Settings
          --es Catagory picture --es ITEM brightness
          --es MOTION SET --es MOTION_VALUE {{ level }}
```

The scripts for the inputs look the same, just with a different command. On the dashboard they are normal buttons, which run the script when you tap them.

For the brightness I wanted a slider, so I created a Number helper (`input_number.tv_brightness`, from 0 to 100) and an automation which runs the script when the value changes:

```yaml
alias: TV brightness slider
triggers:
  - trigger: state
    entity_id: input_number.tv_brightness
actions:
  - action: script.tv_brightness
    data:
      level: "{{ trigger.to_state.state | int }}"
mode: restart
```

I spent way too much time wondering why the slider doesn't work, and it turned out that I created a Counter helper instead of a Number. The slider also works only in one direction - if I change the brightness using the TV remote, Home Assistant will not know about it. Maybe it would be possible to setup a periodical pull of the settings to make sure that state in the HASS reflect the on-device status, but for now i didn't explore it further.
### Using the MiBox remote

The last part was to run all of that from the MiBox remote. For that I used [QuickBars](https://quickbars.app), an app for Android TV which shows the Home Assistant entities on top of whatever you are watching.

I had one problem with it: it couldn't connect to my Home Assistant, even though the address was correct and everything worked from my laptop. I have Home Assistant behind nginx on the standard HTTPS port, but if you don't enter a port, the app always adds `:8123` to the address, even for `https://`. The app tells you to not enter any port, but you can ignore that and just add it by yourself:

```
https://hass.example.com:443
```

After that it connected right away and i was enable to import the entities and setup the panel on a unused "Xiaomi TV+" button.
As a test beside the "Turn off screen" and "switch hdmi" i added two temp sensors and washing machine status because why not.
