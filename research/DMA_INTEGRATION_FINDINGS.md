# DMA integration findings

Evidence: successful isolated API compilation run 51662634443; source inventory run 51662358170; upstream 8192cd_osdep.c inspected directly.

- Lines 3132–3155: hardware state is zeroed during reset; ring DMA address is restored only under CONFIG_NET_PCI and IS_PCIBIOS_TYPE. A new allocation owner must survive this reset.
- Line 13029: legacy coherent allocation uses pci_alloc_consistent.
- Lines 13578–13582: error cleanup reconstructs DMA address by subtracting page alignment. Modern coherent allocation must retain the exact original CPU pointer, DMA handle and allocation size instead.
- Line 14639: another teardown path uses kfree on alloc_dma_buf. Coherent memory cannot be released by kfree.

Integration decision: introduce a separate allocation owner outside reset-cleared hardware state, use matched allocation/free operations and distinguish static, streaming and coherent memory. Do not enable the new path until all cleanup paths are covered. Actual RTL8672 bus and DMA coherency remain unverified.

This is source review, not a driver patch or hardware validation. The two host compilation errors remain open.
