/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <linux/dma-mapping.h>
#include "../dma_ring.h"
static int allocations, releases, fail;
static _Alignas(4096) char storage[4096];
static struct device dev;
void *dma_alloc_coherent(struct device *d, size_t n, dma_addr_t *a, int flags)
{
    assert(d == &dev && n == sizeof storage && flags == GFP_KERNEL);
    if (fail) return 0;
    ++allocations; *a = 0x12340000; return storage;
}
void dma_free_coherent(struct device *d, size_t n, void *p, dma_addr_t a)
{
    assert(d == &dev && n == sizeof storage && p == storage && a == 0x12340000);
    ++releases;
}
int main(void)
{
    struct td5130_dma_owner o = {0};
    assert(td5130_dma_alloc(&o, 0, sizeof storage) == -EINVAL);
    assert(td5130_dma_alloc(&o, &dev, 0) == -EINVAL);
    fail = 1;
    assert(td5130_dma_alloc(&o, &dev, sizeof storage) == -ENOMEM);
    assert(!o.cpu && !o.dev && !o.size && !o.dma);
    fail = 0;
    assert(td5130_dma_alloc(&o, &dev, sizeof storage) == 0);
    assert(td5130_dma_alloc(&o, &dev, sizeof storage) == -EBUSY);
    td5130_dma_release(&o);
    td5130_dma_release(&o);
    assert(allocations == 1 && releases == 1);
    assert(!o.cpu && !o.dev && !o.size && !o.dma);
    assert(td5130_dma_alloc(&o, &dev, sizeof storage) == 0);
    td5130_dma_release(&o);
    assert(allocations == 2 && releases == 2);
    struct td5130_dma_ring ring = {0};
    struct td5130_ring_view view;
    assert(td5130_ring_view(&ring, 0, 64, 64, &view) == -EINVAL);
    assert(td5130_dma_alloc(&ring.owner, &dev, sizeof storage) == 0);
    assert(td5130_ring_view(&ring, 64, 128, 64, &view) == 0);
    assert(view.cpu == storage + 64 && view.dma == 0x12340040 && view.size == 128);
    assert(td5130_ring_view(&ring, 4090, 64, 1, &view) == -EINVAL);
    assert(td5130_ring_view(&ring, 1, 64, 64, &view) == -EINVAL);
    assert(td5130_ring_view(&ring, 0, 64, 3, &view) == -EINVAL);
    assert(td5130_ring_view(&ring, 0, 0, 64, &view) == -EINVAL);
    assert(td5130_ring_view(&ring, 0, 64, 64, 0) == -EINVAL);
    ring.owner.dma = UINT64_MAX - 31;
    assert(td5130_ring_view(&ring, 64, 64, 1, &view) == -EINVAL);
    ring.owner.dma = 0x12340000;
    td5130_dma_release(&ring.owner);
    assert(td5130_ring_view(&ring, 0, 64, 64, &view) == -EINVAL);
    assert(allocations == 3 && releases == 3);
    return 0;
}
