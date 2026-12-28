#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Fail individual allocations in the prepared mt76 DMA paths."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

STUB = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>

typedef unsigned int u32;
struct mt76_queue {
    int ndesc, queued, buf_size, hw_idx;
    void *regs, *dev, *desc, *page_pool;
    int *entry;
};
struct mt76_dev {
    struct { char regs[16]; } mmio;
    struct mt76_queue q_rx[3];
};
struct mt7996_dev { struct mt76_dev mt76; };
struct mt76_wed_rro_desc { int x; };
struct airoha_npu_tx_dma_desc { int x; };
struct airoha_npu_rx_dma_desc { int x; };
struct mt76_desc { int x; };
static int failure, init_error, npu_error, freed, drained, napi, late, running;
#define MT_RING_SIZE 1
#define spin_lock_init(...) ((void) 0)
#define mt76_queue_is_wed_rro_ind(q) 0
#define mt76_queue_is_npu_tx(q) 0
#define mt76_queue_is_npu_rx(q) 0
#define dmam_alloc_coherent(...) (failure == 1 ? NULL : &failure)
#define mt76_dma_queue_magic_cnt_init(...) ((void) 0)
#define devm_kzalloc(...) (failure == 2 ? NULL : &failure)
#define mt76_create_page_pool(dev,q) (failure == 3 ? -ENOSPC : ((q)->page_pool = (q), 0))
#define mt76_npu_queue_setup(...) ((void) 0)
#define mt76_wed_dma_setup(dev,q,r) (failure == 4 ? ((q)->queued = 1, -EIO) : 0)
#define mtk_wed_device_active(...) 0
#define mtk_wed_get_rx_capa(...) 0
#define mt76_queue_is_wed_rro(q) 0
#define mt76_queue_is_wed_tx_free(q) 0
#define mt76_queue_is_rx(dev,q) 1
#define mt76_dma_queue_reset(...) ((void) 0)
#define mt76_for_each_q_rx(dev,i) for (i=0; i<3; ++i) if ((dev)->q_rx[i].ndesc)
#define mt76_queue_rx_cleanup(dev,q) mt76_dma_rx_cleanup(&(dev)->mt76, q)
static void mt76_dma_rx_cleanup(struct mt76_dev *dev, struct mt76_queue *q) {
    assert(q->ndesc && q->page_pool == q);
    q->queued = 0;
    ++drained;
}
static void page_pool_destroy(struct mt76_queue *q) {
    assert(q && !q->queued && q->page_pool == q);
    ++freed;
}
#define mt7996_dma_init_queues(dev) init_error
#define netif_napi_add_tx(...) (++napi)
#define napi_enable(...) assert(napi == 1)
#define mt7996_npu_rx_queues_init(dev) npu_error
#define mt7996_dma_rx_napi_disable(dev) assert(napi == 1)
#define mt7996_dma_cleanup(dev) (++late)
#define mt7996_dma_enable(dev, reset) (++running)
"""

TEST = r"""
int main(void) {
    struct mt7996_dev dev = {};
    int errors[] = {0, -ENOMEM, -ENOMEM, -ENOSPC, -EIO};

    for (failure = 1; failure <= 4; failure++) {
        struct mt76_queue q = {};
        assert(mt76_dma_alloc_queue(&dev.mt76, &q, 0, 8, 100, 0) == errors[failure]);
        assert(!q.ndesc && !q.page_pool && !q.queued);
    }
    assert(freed == 1 && drained == 1);
    failure = 0;
    for (int i = 0; i < 3; i += 2) {
        struct mt76_queue *q = &dev.mt76.q_rx[i];
        assert(!mt76_dma_alloc_queue(&dev.mt76, q, i, 8, 100, 0));
        assert(q->ndesc == 8 && q->page_pool == q);
    }
    init_error = -ENOMEM;
    assert(mt7996_dma_init(&dev) == -ENOMEM);
    assert(freed == 3 && drained == 3 && !napi && !late && !running);
    for (int i = 0; i < 3; i++)
        assert(!dev.mt76.q_rx[i].ndesc && !dev.mt76.q_rx[i].page_pool);
    init_error = 0;
    npu_error = -EIO;
    assert(mt7996_dma_init(&dev) == -EIO && napi == 1 && late == 1 && !running);
    napi = npu_error = 0;
    assert(!mt7996_dma_init(&dev) && napi == 1 && late == 1 && running == 1);
}
"""


def function(path, name):
    source = path.read_text()
    start = source.index(name + '(')
    return source[start:source.index('\n}\n', start) + 3]


def main(root):
    alloc = function(root / 'dma.c', 'static int\nmt76_dma_alloc_queue')
    init = function(root / 'mt7996/dma.c', 'int mt7996_dma_init')
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    with tempfile.TemporaryDirectory(prefix='dma-') as directory:
        exe = Path(directory) / 'dma'
        subprocess.run([*cc, '-std=gnu11', '-x', 'c', '-', '-o', exe],
                       input=STUB + alloc + init + TEST, text=True, check=True)
        subprocess.run([exe], check=True)
    print('PASS partial DMA allocation, RX pool unwind and NPU cleanup')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
