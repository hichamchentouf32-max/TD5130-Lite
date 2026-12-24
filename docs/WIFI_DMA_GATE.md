# Wi-Fi DMA architecture gate

Host diagnostic run 51662082161 reports two remaining compiler diagnostics: virt_to_bus and KSEG1ADDR. This is a single translation unit on x86, not a complete driver build.

The legacy cache sync helper converts a CPU pointer to a bus address before DMA synchronization. A modern port must retain the DMA handle returned by the original mapping, check mapping errors, preserve direction and size, and unmap once. Do not replace virt_to_bus with virt_to_phys.

The legacy descriptor ring uses a static buffer and an uncached MIPS alias via KSEG1ADDR. A portable PCI implementation should evaluate dma_alloc_coherent and dma_free_coherent, with matching allocation lifetime, descriptor alignment, DMA mask and error cleanup. The RTL8672 integrated bus may require different platform operations; verify the actual board before selecting a path.

Next gates: inventory allocation and release paths; verify bus and SoC; build the target kernel; compile all driver objects; validate DMA and timer lifetime; test AP+STA on authorized hardware. No flash image or runtime validation exists yet.
