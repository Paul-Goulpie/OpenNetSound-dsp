#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate the OpenNetSound SigmaStudio+ project of the TA4100.

The project is built from scratch in a running SigmaStudio+ through its
scripting server (Apache Thrift, TCP port 9090), saved, exported, and the
export is turned into the firmware source of meta-opennetsound with
`ons-dspfw import`. The register values of the firmware are then checked
against the values expected for the board: SigmaStudio+ accepts any text for
a property without an error, the check is what catches a wrong one.

The Python client of the scripting API is the one installed with
SigmaStudio+ (Examples/ScriptingClient/Python); it needs the `thrift`
package (requirements.txt).

Warning: the project open in SigmaStudio+ is closed without being saved.
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile

PROJECT = "opennetsound-ta4100"
HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULT_SIGMASTUDIO = os.path.expanduser(
    "~/.wine-sigmastudio/drive_c/Analog Devices/SigmaStudioPlus-Rel3.5")
DEFAULT_ONS_DSPFW = os.path.join(
    HERE, "..", "meta-opennetsound", "recipes-bsp", "opennetsound-dsp-firmware",
    "files", "ons-dspfw")

PLUGIN = "AnalogDevices.Plugins."
USBI = PLUGIN + "Communication.USBi_v1.0.0.0"
CUSTOM_PLATFORM = PLUGIN + "Platforms.CustomPlatform_v1.0.0.0"
ADAU1452 = PLUGIN + "Processors.ADAU1452_v1.0.0.0"
INPUT_0_15 = PLUGIN + "Algorithms.IO.Sigma300.Sample.Input0to15_v1.0.0.0"
INPUT_16_31 = PLUGIN + "Algorithms.IO.Sigma300.Sample.Input16to31_v1.0.0.0"
OUTPUT = PLUGIN + "Algorithms.Sigma300.Output_v1.0.0.0"
VOLUME = PLUGIN + "Algorithms.Gain.Sigma300.Sample.SingleVolumeControl_v1.0.0.0"
MUTE = PLUGIN + "Algorithms.Gain.Sigma300.Sample.Mute_v1.0.0.0"
ENVELOPE = PLUGIN + "Algorithms.DynamicsProcessors.Sigma300.Sample.EnvelopePeak_v1.0.0.0"
READBACK = PLUGIN + "Algorithms.BasicAlgorithms.Sigma300.Sample.DSPReadBack_v1.0.0.0"

DSP = "ADAU1452_0"
SCHEMATIC = "ADAU145xSchematic_0"

# Serial ports. SDATA_IN0/OUT0 (channels 0-7): PCM3168A, clocks from the
# codec. SDATA_IN1/OUT1 (channels 16-23): SAI2 of the SoC, the DSP is the
# clock master. TDM of 8 slots of 32 bits, left justified, 24-bit words,
# frame starting on the rising edge of LRCLK. Ports 2 and 3 are unused and
# stay clock slaves so that they do not drive their pins.
TDM8 = {
    "TDM_MODE": "8 channels, 32 bit/channel",
    "DATA_FMT": "Left justified",
    "WORD_LEN": "24 bits",
    "LRCLK_MODE": "50/50 duty cycle clock",
    "LRCLK_POL": "Postive polarity",     # spelling of SigmaStudio+
    "BCLK_POL": "Negative polarity",
}
CLOCK_SLAVE = {
    "LRCLK_SRC": "Slave from CLK domain 0",
    "BCLK_SRC": "Slave from CLK domain 0",
}
CLOCK_MASTER = {
    "LRCLK_SRC": "LRCLK is master",
    "BCLK_SRC": "BCLK is master",
}
UNUSED_PORT = {
    "TDM_MODE": "2 channels, 32 bit/channel",
    "DATA_FMT": "Left justified",
    "WORD_LEN": "24 bits",
    "LRCLK_MODE": "50/50 duty cycle clock",
    "LRCLK_POL": "Negative polarity",
    "BCLK_POL": "Negative polarity",
}
UNUSED_OUTPUT_PORT = dict(UNUSED_PORT, DATA_FMT="I2S - BCLK delay by 1")

# SERIAL_BYTE_x_0: x = 0-3 for SDATA_IN0-3, 4-7 for SDATA_OUT0-3
SERIAL_PORTS = {
    0: {**TDM8, **CLOCK_SLAVE},
    1: {**TDM8, **CLOCK_MASTER},
    2: {**UNUSED_PORT, **CLOCK_SLAVE},
    3: {**UNUSED_PORT, **CLOCK_SLAVE},
    4: {**TDM8, **CLOCK_SLAVE},
    5: {**TDM8, **CLOCK_MASTER},
    6: {**UNUSED_OUTPUT_PORT, **CLOCK_SLAVE},
    7: {**UNUSED_OUTPUT_PORT, **CLOCK_SLAVE},
}

# MP6-MP9, MP12, MP13: outputs towards the SoC, high at start
MP_OUTPUTS = (6, 7, 8, 9, 12, 13)

# Clock generator 1 at 48 kHz from the 294.912 MHz PLL output: N/M = 1/6.
# The PLL and CLKOUT are set by the kernel driver.
CLOCKS = {
    "CLK_GEN1_M_reg_CLOCKGEN1_M": "6",
    "CLK_GEN1_N_reg_CLOCKGEN1_N": "1",
}

# Routing, serial input channel -> serial output channel, with the name of
# the channel in the controls
ROUTES = [(16 + i, i, "Playback %d" % (i + 1)) for i in range(8)]   # SoC -> DAC
ROUTES += [(i, 16 + i, "Capture %d" % (i + 1)) for i in range(8)]   # ADC -> SoC

# Test program for the latency measurement (--loopback): the capture slots of
# the SoC get its own playback slots back, through the same processing, in
# place of the ADC. The DAC still gets the playback slots.
LOOPBACK_ROUTES = ROUTES[:8] + [(16 + i, 16 + i, "Capture %d" % (i + 1)) for i in range(8)]

# Processing of each channel: volume, then mute, then the output. The peak
# meter follows the volume, before the mute, so that a muted channel still
# shows its signal. Volume and mute ramp (RC slew) to avoid clicks.
#
# Controls of each channel, as exposed by the kernel driver (ALSA bytes
# controls holding one 8.24 fixed-point word, big endian):
#   "<channel> Volume"           linear gain, 0x01000000 = 0 dB (maximum)
#   "<channel> Switch"           0x01000000 = sound on, 0 = muted
#   "ReadBack <channel> Peak"    peak envelope, 0x01000000 = 0 dBFS, read from
#                                the DSP at each read
VOLUME_SETTINGS = {"SlewType": "RC", "GainMin": "-80", "GainMax": "0", "Gain": "0"}
MUTE_SETTINGS = {"SlewType": "RC", "Mute": "false"}
ENVELOPE_SETTINGS = {"Hold": "0", "Decay": "10"}

# Register values the firmware must hold: these are the values of the
# board, decoded and checked against the original firmware.
EXPECTED = {
    "SERIAL_BYTE_0_0": 0x010A, "SERIAL_BYTE_1_0": 0x910A,
    "SERIAL_BYTE_2_0": 0x0008, "SERIAL_BYTE_3_0": 0x0008,
    "SERIAL_BYTE_4_0": 0x010A, "SERIAL_BYTE_5_0": 0x910A,
    "SERIAL_BYTE_6_0": 0x0000, "SERIAL_BYTE_7_0": 0x0000,
    "CLK_GEN1_M": 0x0006, "CLK_GEN1_N": 0x0001,
}
EXPECTED.update({"MP%d_MODE" % n: 0x0007 for n in MP_OUTPUTS})
EXPECTED.update({"MP%d_WRITE" % n: 0x0001 for n in MP_OUTPUTS})
# Reset values, for registers that SigmaStudio+ leaves out of the sequence
RESET_VALUES = {"SERIAL_BYTE_%d_0" % n: 0 for n in range(8)}
RESET_VALUES.update({"CLK_GEN1_M": 0x0006, "CLK_GEN1_N": 0x0001})


class GenerateError(Exception):
    pass


def windows_path(path):
    """Path of a Linux file as seen by SigmaStudio+ under Wine."""
    return "Z:" + os.path.abspath(path).replace("/", "\\")


class Studio:
    """Calls to the SigmaStudio+ scripting server, failing on any error."""

    def __init__(self, sigmastudio, host, port):
        client_dir = os.path.join(sigmastudio, "Examples", "ScriptingClient", "Python")
        if not os.path.isdir(os.path.join(client_dir, "PythonClient")):
            raise GenerateError("no SigmaStudio+ scripting client in %s" % client_dir)
        sys.path.insert(0, client_dir)
        from thrift.protocol import TBinaryProtocol
        from thrift.transport import TSocket
        from PythonClient.SdkScripting.SdkScripting import Client
        from PythonClient.SdkScripting.ttypes import Position
        self.Position = Position
        self.transport = TSocket.TSocket(host, port)
        self.transport.setTimeout(300000)
        self.client = Client(TBinaryProtocol.TBinaryProtocol(self.transport))
        try:
            self.transport.open()
        except Exception as err:
            raise GenerateError("cannot reach SigmaStudio+ on %s:%d: %s" % (host, port, err))

    def close(self):
        self.transport.close()

    def call(self, name, *args):
        result = getattr(self.client, name)(*args)
        if not result.IsSuccess:
            raise GenerateError("%s%r failed: %s" % (name, args, " ".join(result.Message)))
        return result.Message

    def add(self, canvas, plugin, x, y):
        message = self.call("AddShape", canvas, plugin, self.Position(x, y))
        uid = [m[4:] for m in message if m.startswith("Uid:")]
        if not uid:
            raise GenerateError("no UID for the new %s" % plugin)
        return uid[0]

    def set(self, uid, prop, value):
        self.call("UpdatePropertiesV2", uid, prop, value)
        read = self.client.Read(uid, prop).ParamValue
        if read != value:
            raise GenerateError("%s.%s is %r, not %r" % (uid, prop, read, value))

    def connect(self, source, source_pin, target, target_pin):
        self.call("AddConnectionV2", source, source_pin, target, target_pin)

    def block(self, plugin, x, y, label, settings):
        uid = self.add(SCHEMATIC, plugin, x, y)
        # Labels take no spaces
        self.call("UpdateLabel", uid, label.replace(" ", "_"))
        for prop, value in settings.items():
            self.set(uid, prop, value)
        return uid


def build_project(studio, routes):
    """Build the project, return the controls as NAME=MODULE.PARAMETER."""
    studio.call("CloseProject")
    message = studio.call("CreateNewProject", PROJECT)
    found = re.search(r"Controller Uid is :(\S+) and Canvas Uid is (\S+)", " ".join(message))
    if not found:
        raise GenerateError("unexpected answer to CreateNewProject: %s" % message)
    pc, diagram = found.groups()

    # System: the USBi adaptor is never used, SigmaStudio+ only needs a
    # control link to the platform to link the program.
    usbi = studio.add(diagram, USBI, 550, 200)
    platform = studio.add(diagram, CUSTOM_PLATFORM, 850, 250)
    if studio.add(platform, ADAU1452, 300, 300) != DSP:
        raise GenerateError("the processor is not %s" % DSP)
    studio.connect(pc, "USB", usbi, "USB")
    studio.connect(usbi, "SPI", platform, "SPI Slave Port(%s)" % DSP)

    for prop, value in CLOCKS.items():
        studio.set(DSP, prop, value)
    for port, fields in SERIAL_PORTS.items():
        for field, value in fields.items():
            studio.set(DSP, "SERIAL_BYTE_%d_0_reg_%s" % (port, field), value)
    for n in MP_OUTPUTS:
        studio.set(DSP, "MP%d_MODE_reg_MP_ENABLE" % n, "Multipurpose function (MP%d)" % n)
        studio.set(DSP, "MP%d_MODE_reg_MP_MODE" % n, "Output without pull-up")
        studio.set(DSP, "MP%d_WRITE_reg_MP_REG_WRITE" % n, "MP pin output on")

    # Schematic: each input block on the left, and in front of it one row
    # per routed channel: volume, mute and output, with the peak meter below
    top = {0: 50, 16: 1200}
    inputs = {0: studio.add(SCHEMATIC, INPUT_0_15, 50, top[0]),
              16: studio.add(SCHEMATIC, INPUT_16_31, 50, top[16])}
    used = {src for src, _, _ in routes}
    for base, uid in inputs.items():
        for ch in range(16):
            studio.set(uid, "InUseCh%d" % (base + ch), "true" if base + ch in used else "false")
    controls = []
    rows = []
    for src, dst, name in routes:
        y = top[src // 16 * 16] + 130 * (src % 16)
        # A second route from the same input goes to the right of the first
        x = 1000 * rows.count(src)
        rows.append(src)
        volume = studio.block(VOLUME, x + 350, y, name + " Volume", VOLUME_SETTINGS)
        mute = studio.block(MUTE, x + 550, y, name + " Switch", MUTE_SETTINGS)
        out = studio.block(OUTPUT, x + 750, y, name, {"SelectedOPChannel": "Ch%d" % dst})
        envelope = studio.block(ENVELOPE, x + 550, y + 60, name + " Envelope", ENVELOPE_SETTINGS)
        readback = studio.block(READBACK, x + 750, y + 60, name + " Peak", {})
        studio.connect(inputs[src // 16 * 16], "Ch%d_out" % src, volume, "Input0")
        studio.connect(volume, "Output0", mute, "Input0")
        studio.connect(mute, "Output0", out, "Input")
        studio.connect(volume, "Output0", envelope, "Input")
        studio.connect(envelope, "Output", readback, "Input")
        # The export names the modules by their label
        label = name.replace(" ", "_")
        controls += ["%s Volume=%s_Volume.Gain" % (name, label),
                     "%s Switch=%s_Switch.Mute" % (name, label),
                     "ReadBack %s Peak=%s_Peak.Value" % (name, label)]
    return controls


def check_firmware_source(path, controls):
    values = dict(RESET_VALUES)
    names = set()
    with open(path, encoding="utf-8") as source:
        for line in source:
            words = line.split()
            if len(words) == 3 and words[0] == "reg":
                values[words[1]] = int(words[2], 0)
            found = re.match(r'control\s+"([^"]+)"', line)
            if found:
                names.add(found.group(1))
    errors = ["%s is 0x%04x, expected 0x%04x" % (name, values.get(name, -1), value)
              for name, value in EXPECTED.items() if values.get(name) != value]
    errors += ["no control %s" % name for name in controls if name not in names]
    if errors:
        raise GenerateError("wrong registers in %s:\n  %s" % (path, "\n  ".join(errors)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9090)
    parser.add_argument("--sigmastudio", default=DEFAULT_SIGMASTUDIO,
                        help="SigmaStudio+ installation directory, as a Linux path")
    parser.add_argument("--ons-dspfw", default=DEFAULT_ONS_DSPFW,
                        help="the ons-dspfw tool of meta-opennetsound")
    parser.add_argument("--export-dir",
                        help="directory of the SigmaStudio+ export, outside of this "
                             "repository (default: a temporary directory)")
    parser.add_argument("-o", "--output",
                        help="firmware source to write, e.g. meta-opennetsound/recipes-bsp/"
                             "opennetsound-dsp-firmware/files/ta4100.dspfw")
    parser.add_argument("--loopback", action="store_true",
                        help="test program sending the playback slots of the SoC back to "
                             "its capture slots, for latency measurements; the project is "
                             "saved in the export directory, not in this repository")
    args = parser.parse_args()

    export_dir = args.export_dir or tempfile.mkdtemp(prefix="ons-dsp-export-")
    if os.path.commonpath([os.path.abspath(export_dir), HERE]) == HERE:
        print("generate.py: the export must stay outside of this repository", file=sys.stderr)
        return 1
    os.makedirs(export_dir, exist_ok=True)
    output = args.output or os.path.join(export_dir, "ta4100.dspfw")

    try:
        studio = Studio(args.sigmastudio, args.host, args.port)
        try:
            print("building the project")
            if args.loopback:
                controls = build_project(studio, LOOPBACK_ROUTES)
                project = os.path.join(os.path.abspath(export_dir), PROJECT + "-loopback.ssprj")
            else:
                controls = build_project(studio, ROUTES)
                project = os.path.join(HERE, PROJECT + ".ssprj")
            studio.call("SaveProject", windows_path(project))
            print("saved %s" % project)
            # Export does not compile: it takes the last compiled program.
            # The connection to the USBi fails without an error and is not
            # needed.
            studio.call("LinkCompileConnect")
            studio.call("Export", PROJECT, windows_path(export_dir))
            print("exported to %s" % export_dir)
        finally:
            studio.close()
        txbuffer = os.path.join(export_dir, "%s_%s_TxBuffer.dat" % (PROJECT, SCHEMATIC))
        command = [sys.executable, args.ons_dspfw, "import", txbuffer, "-o", output]
        for control in controls:
            command += ["-c", control]
        subprocess.run(command, check=True)
        check_firmware_source(output, [c.split("=")[0] for c in controls])
        print("wrote %s, registers checked" % output)
    except (GenerateError, OSError, subprocess.CalledProcessError) as err:
        print("generate.py: %s" % err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
