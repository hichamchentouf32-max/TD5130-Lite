/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TD5130_DMA_RING_H
#define TD5130_DMA_RING_H
#include "dma_owner.h"
struct td5130_dma_ring {
    struct td5130_dma_owner owner;
};
struct td5130_ring_view {
    void *cpu;
    dma_addr_t dma;
    size_t size;
};
/* A borrowed view: valid only while owner is live and serialized. */
static inline int td5130_ring_view(const struct td5130_dma_ring *r,
                                 size_t offset, size_t size, size_t alignment,
                                 struct td5130_ring_view *v)
{
    const struct td5130_dma_owner *o = &r->owner;
    if (!v)
        return -EINVAL;
    *v = (struct td5130_ring_view){0};
    if (!o->cpu || !size || !alignment ||
        (alignment & (alignment - 1)) ||
        offset > o->size || size > o->size - offset ||
        offset > (dma_addr_t)~(dma_addr_t)0 - o->dma)
        return -EINVAL;
    if (((o->dma + offset) & (alignment - 1)) ||
        (((unsigned long)o->cpu + offset) & (alignment - 1)))
        return -EINVAL;
    /* The entire DMA interval must be representable, not just its start. */
    if (size - 1 > (dma_addr_t)~(dma_addr_t)0 - (o->dma + offset))
        return -EINVAL;
    v->cpu = (char *)o->cpu + offset;
    v->dma = o->dma + offset;
    v->size = size;
    return 0;
}
#endif
