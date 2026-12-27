# Experimental offline rootfs boot contract

The earlier rootfs included an inittab but did not require
`CONFIG_FEATURE_USE_INITTAB=y` in its acceptance checks. The new stage refuses
a BusyBox whose saved configuration does not explicitly enable that option.
It also checks the reported executable applet list and candidate ELF profile.

The default experimental init configuration has only a sysinit action. The
script requests proc and sysfs mounts and exits at the first failed command.
There is no automatic shell, remote service, DHCP client launch or Wi-Fi.
Network applets remain available for subsequent authorized test stages.
This is a host-generated research baseline, not an operational router.

The fixed prior candidate is downloaded by the focused GitHub workflow.
QEMU generic MIPS is only used for applet enumeration and shell syntax checks.
The workflow compares two reproducible SquashFS builds for each of xz and gzip
and compares the extracted manifest (paths, data hashes, modes, symlink
targets) with the stage. The images are not release artifacts.

Unresolved: actual CPU/ABI, kernel init and inittab behavior on the target,
early console/device nodes, proc/sysfs mounts, writable temporary filesystem,
supported SquashFS decompressor, memory limits, Ethernet, Wi-Fi and recovery.
No native boot or flash permission is claimed.
