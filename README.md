# OpenNetSound DSP program

*[Version française](README-fr.md)*

SigmaStudio+ project of the ADAU1452 SigmaDSP program of OpenNetSound, written from scratch
(see [ADR-0007](https://github.com/Paul-Goulpie/OpenNetSound-yocto/blob/wrynose/docs/adr/0007-dsp-driver-and-firmware.md)).

The DSP sits between the SAI2 of the SoC and the PCM3168A codec. The project is only needed
to change the DSP program: its export is converted into a firmware file by `ons-dspfw`
(meta-opennetsound, `recipes-bsp/opennetsound-dsp-firmware`), and the build only uses the
exported files.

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

## Updating the firmware

1. Change the program in SigmaStudio+, save the project and compile it
   (Action > Link Compile, Shift+F7).
2. Export the download sequence: Action > Export System Files, into a directory outside this
   repository. The exported files carry the Analog Devices license notice and are not
   published: only the values they hold go into the firmware source.
3. Write the firmware source in meta-opennetsound:

   ```sh
   ons-dspfw import <export dir>/opennetsound-ta4100_ADAU145xSchematic_0_TxBuffer.dat \
       -o meta-opennetsound/recipes-bsp/opennetsound-dsp-firmware/files/ta4100.dspfw
   ```

   `ons-dspfw` is in `recipes-bsp/opennetsound-dsp-firmware/files/`. The import leaves out
   the registers that the kernel driver sets itself (soft reset, hibernate, PLL, CLKOUT).
4. Commit the project here, then the firmware source in meta-opennetsound with the commit of
   the project in its message.

The program can be tried on a board without a new image: build it with
`ons-dspfw build ta4100.dspfw -o ta4100-dsp.bin`, copy it to
`/lib/firmware/opennetsound/ta4100-dsp.bin` and restart.

## Project

- Platform: a custom platform with the ADAU1452, controlled over SPI. The USBi adaptor of the
  system view is never used: SigmaStudio+ only needs it to link the program.
- Clocks: 12.288 MHz on MCLK, PLL divided by 4 and multiplied by 96, CLKOUT at 256 fs,
  clock generator 1 at 48 kHz.
- Serial port 0 (serial inputs and outputs 0-7): codec, clocks from the codec. Serial port 1
  (serial inputs and outputs 16-23): SAI2 of the SoC, clocks from the DSP. Both in TDM of 8
  slots of 32 bits, left justified, 24-bit words.
- MP6 to MP9, MP12 and MP13: outputs towards the SoC.
- Program: pass-through, SoC slots to the DAC and ADC slots to the SoC.

## License

MIT, see [COPYING.MIT](COPYING.MIT).
