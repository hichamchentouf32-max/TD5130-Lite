/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TD5130_DMA_OWNER_H
#define TD5130_DMA_OWNER_H
#include <linux/dma-mapping.h>
#include <linux/errno.h>
struct td5130_dma_owner {
    struct device *dev;
    void *cpu;
    dma_addr_t dma;
    size_t size;
};
/* Owner must be zero-initialized, serialized and outside reset-cleared state. */
static inline int td5130_dma_alloc(struct td5130_dma_owner *o,
                                  struct device *dev, size_t size)
{
    void *cpu;
    dma_addr_t dma;
    if (!dev || !size)
        return -EINVAL;
    if (o->cpu)
        return -EBUSY;
    cpu = dma_alloc_coherent(dev, size, &dma, GFP_KERNEL);
    if (!cpu)
        return -ENOMEM;
    o->dev = dev;
    o->cpu = cpu;
    o->dma = dma;
    o->size = size;
    return 0;
}
/* Caller must stop DMA and synchronize interrupts before release. */
static inline void td5130_dma_release(struct td5130_dma_owner *o)
{
    if (!o->cpu)
        return;
    dma_free_coherent(o->dev, o->size, o->cpu, o->dma);
    *o = (struct td5130_dma_owner){0};
}
#endif
