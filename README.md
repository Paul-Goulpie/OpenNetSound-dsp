# OpenNetSound DSP program

*[Version française](README-fr.md)*

SigmaStudio+ project of the ADAU1452 SigmaDSP program of OpenNetSound, written from scratch
(see [ADR-0007](https://github.com/Paul-Goulpie/OpenNetSound-yocto/blob/wrynose/docs/adr/0007-dsp-driver-and-firmware.md)).

The DSP sits between the SAI2 of the SoC and the PCM3168A codec. The project is not edited by
hand: `generate.py` builds it from scratch in SigmaStudio+ through its scripting server, so
that the whole DSP configuration is written down and versioned in this script. The export of
the project is converted into the firmware source of meta-opennetsound by `ons-dspfw`
(`recipes-bsp/opennetsound-dsp-firmware`); the image build only uses that source.

## Installing SigmaStudio+ on Linux with Wine

SigmaStudio+ is a 32-bit Windows .NET application. It does not start with the .NET
replacement installed by default by Wine (wine-mono): the splash screen fails with
`XamlParseException` / `DevExpress.Xpf.Core.Internal.SvgImageSourceConverter`. It runs with
the Microsoft .NET Framework 4.8 in a dedicated Wine prefix.

Tested with Wine 11.14 (32-bit installation), winetricks 20260125 and SigmaStudio+ Rel 3.5.

1. Download the SigmaStudio+ installer (`adi_sigmastudioplus-rel3.5.0.exe`) from the
   Analog Devices web site (an account is needed).
2. Create a dedicated 32-bit prefix, replace wine-mono with the .NET Framework 4.8 and
   install the base Microsoft fonts:

   ```sh
   export WINEPREFIX=$HOME/.wine-sigmastudio WINEARCH=win32
   wineboot -i
   winetricks -q --force remove_mono
   winetricks -q dotnet48 corefonts
   ```

   The .NET installation takes about ten minutes.
3. Install SigmaStudio+ in this prefix, keeping the default paths:

   ```sh
   WINEPREFIX=$HOME/.wine-sigmastudio wine adi_sigmastudioplus-rel3.5.0.exe
   ```

4. Start it:

   ```sh
   WINEPREFIX=$HOME/.wine-sigmastudio wine "C:\\Analog Devices\\SigmaStudioPlus-Rel3.5\\Host\\SigmaStudioPlus.exe"
   ```

Messages such as `err:ole:CoGetContextToken`, `AsyncCausalityTracer` or `no Kerberos
support` in the terminal are harmless. The USB drivers of the Analog Devices interface boxes
do not work under Wine: they are not needed, the program is not downloaded from
SigmaStudio+ but exported and loaded by the kernel driver.

## Generating the project and the firmware

### Principle

- `generate.py` holds the description of the board (clocks, serial ports, multipurpose pins)
  and of the program (routing, processing of each channel, controls), as Python data.
- It drives a running SigmaStudio+ through its scripting server: Apache Thrift, binary
  protocol, TCP port 9090. The interface is described by `SdkScripting.Thrift`, and the
  Python client generated from it is installed with SigmaStudio+, in
  `Examples/ScriptingClient/`; `generate.py` uses that client, it is not copied here.
- It closes the project open in SigmaStudio+ **without saving it**, creates a new project,
  adds the USBi adaptor, the custom platform and the ADAU1452, sets the registers, builds the
  schematic, then saves `opennetsound-ta4100.ssprj`, compiles and exports the project. The
  export of the API does not compile by itself: it takes the last compiled program, so the
  script compiles first (`LinkCompileConnect`; the connection to the USBi fails without an
  error and is not needed).
- It runs `ons-dspfw import` on the export, with the list of the parameters to expose as
  ALSA controls, then checks the register values of the firmware source against the values
  of the board, and that every control is there. SigmaStudio+ accepts any text for a property
  without an error: this check is what catches a wrong setting.
- The export goes to a directory outside this repository (a temporary directory by default):
  the exported files carry the Analog Devices license notice and are not published. Only
  the values they hold go into the firmware source.
- The generation is reproducible: two runs give the same project file and the same firmware.

### Preparing

1. Install SigmaStudio+ with Wine (above).
2. Create the Python environment, once:

   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

3. Clone meta-opennetsound next to this repository (`../meta-opennetsound`), or give the
   path of `ons-dspfw` with `--ons-dspfw`.

### Generating

1. Start SigmaStudio+ (above). Its scripting server starts with it.
2. Run:

   ```sh
   .venv/bin/python generate.py \
       -o ../meta-opennetsound/recipes-bsp/opennetsound-dsp-firmware/files/ta4100.dspfw
   ```

   It takes about 40 seconds. Without `-o`, the firmware source is written in the export
   directory, to try a change without touching meta-opennetsound. `--export-dir` keeps the
   export in a given directory, `--sigmastudio` gives another installation directory.
3. Commit the script and the project file here, then the firmware source in
   meta-opennetsound with the commit of this repository in its message.

To change the program, change `generate.py`, not the project in SigmaStudio+: a change made
in the window is lost at the next generation. The window is still useful to look at the
result, or to find the name and the values of a property (`GetPluginProperties` of the API,
or the `.ssprj` file, which is JSON).

The program can be tried on a board without a new image: build it with
`ons-dspfw build ta4100.dspfw -o ta4100-dsp.bin`, copy it to
`/lib/firmware/opennetsound/ta4100-dsp.bin` and restart.

### Loopback program for latency measurements

`--loopback` builds a test program where the capture slots of the SoC get its own playback
slots back, through the same volume, mute and meter, in place of the ADC; the DAC still gets
the playback. It measures the latency of the digital path without any cable, with
`ons-latency` of meta-opennetsound. The project is saved in the export directory, never in
this repository, and the firmware is only for tests:

```sh
.venv/bin/python generate.py --loopback -o /tmp/ta4100-loopback.dspfw
../meta-opennetsound/recipes-bsp/opennetsound-dsp-firmware/files/ons-dspfw \
    build /tmp/ta4100-loopback.dspfw -o /tmp/ta4100-dsp.bin
```

Copy `ta4100-dsp.bin` to `/lib/firmware/opennetsound/` on the board, restart, run
`ons-latency`, then put the normal firmware back.

### Security

The scripting server listens on all the network interfaces (0.0.0.0:9090) and has no
authentication: anybody who reaches this port can drive SigmaStudio+, open and write files
with the rights of the user. Block the port in the firewall of the workstation, or only run
SigmaStudio+ when needed.

## Project

- Platform: a custom platform with the ADAU1452, controlled over SPI. The USBi adaptor of the
  system view is never used: SigmaStudio+ only needs it to link the program.
- Clocks: 12.288 MHz on MCLK, PLL divided by 4 and multiplied by 96 (set by the kernel
  driver), clock generator 1 at 48 kHz.
- Serial port 0 (serial inputs and outputs 0-7): codec, clocks from the codec. Serial port 1
  (serial inputs and outputs 16-23): SAI2 of the SoC, clocks from the DSP. Both in TDM of 8
  slots of 32 bits, left justified, 24-bit words. Ports 2 and 3 are unused clock slaves.
- MP6 to MP9, MP12 and MP13: outputs towards the SoC.
- Program: the 8 SoC slots go to the DAC slots ("Playback 1" to "Playback 8") and the 8 ADC
  slots go to the SoC slots ("Capture 1" to "Capture 8"). Each channel goes through a volume
  and a mute, both with a ramp (RC slew) to avoid clicks; a peak meter (peak envelope with the
  default decay) follows the volume, before the mute, so that a muted channel still shows its
  signal.

## Controls

The kernel driver exposes the parameters of the program as ALSA controls of the sound card.
Each one is a bytes control holding one 8.24 fixed-point word, big endian
(`0x01000000` = 1.0):

| Control | Value |
|---------|-------|
| `Playback N Volume`, `Capture N Volume` | linear gain, from 0 to `0x01000000` (0 dB, the maximum) |
| `Playback N Switch`, `Capture N Switch` | `0x01000000`: sound on, `0`: muted |
| `ReadBack Playback N Peak`, `ReadBack Capture N Peak` | peak level, `0x01000000` = 0 dBFS; read from the DSP at each read |

In dB: `20 * log10(value / 0x01000000)`. Examples with `amixer`:

```sh
amixer -c0 controls | grep Playback
amixer -c0 cset name='Playback 1 Volume' 0x00,0x80,0x00,0x00    # -6 dB
amixer -c0 cset name='Playback 1 Switch' 0x00,0x00,0x00,0x00    # mute
amixer -c0 cget name='ReadBack Playback 1 Peak'
```

Tested on the TA4100: a 1 kHz sine at -20 dBFS on slot 1 reads `0x001997ea` (-20.0 dBFS) at
0 dB and `0x000ccbad` (-26.0 dBFS) at -6 dB; a volume of 0 or a muted switch gives a silent
capture slot.

Limits:

- The capture meters work without a capture stream: the driver keeps the ADC and the codec
  to DSP link powered. The playback meters show the signal of the SoC, so nothing without a
  playback stream; the DAC side is only powered during playback.
- The values are written as they are, without the safeload of the DSP: fine for a control
  of one word, as here.
- The volume and peak values are raw words, the conversion to dB is left to the
  application (API of OpenNetSound).

## License

MIT, see [COPYING.MIT](COPYING.MIT).
