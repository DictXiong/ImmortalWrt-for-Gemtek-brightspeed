#!/usr/bin/env python3
"""Exercise NPU RX assembly, cleanup and PPE admission with host stubs.

Usage: python3 scripts/tests/test-mt76-npu-rx.py /path/to/patched/mt76
Run package/kernel/mt76/prepare first. Requires a host C compiler.
This checks software queue/page ownership, not DMA ordering on real hardware.
"""
import pathlib
import re
import subprocess
import sys
import tempfile


STUBS = r'''
#include <arpa/inet.h>
#include <assert.h>
#include <errno.h>
#include <linux/if_ether.h>
#include <linux/if_packet.h>
#include <linux/nl80211.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint16_t u16;
typedef uint32_t u32;
#define SLOTS 32
#define NPU_RX_DMA_DESC_DONE_MASK (1U << 31)
#define NPU_RX_DMA_DESC_CUR_LEN_MASK 0xffffU
#define NPU_RX_DMA_PKT_COUNT_MASK 0xffU
#define FIELD_GET(mask, value) (((value) & (mask)) >> __builtin_ctz(mask))
#define READ_ONCE(value) (value)
#define unlikely(value) (value)
#define max_t(type, a, b) ((type)(a) > (type)(b) ? (type)(a) : (type)(b))
#define ARRAY_SIZE(array) (sizeof(array) / sizeof((array)[0]))

struct page { char data[2048]; unsigned int returned; };
struct skb_shared_info { int nr_frags; struct page *frags[MAX_SKB_FRAGS]; };
struct wireless_dev { enum nl80211_iftype iftype; bool use_4addr; struct net_device *netdev; };
struct net_device { struct wireless_dev *ieee80211_ptr; bool bridged; };
struct sk_buff {
    struct page *head;
    unsigned int len;
    struct skb_shared_info sh;
    struct net_device *dev;
    bool mac_set;
    int pkt_type;
    u16 protocol;
};
struct airoha_npu_rx_dma_desc { u32 ctrl, info; };
struct mt76_queue_entry { char *buf; uintptr_t dma_addr[1]; int dma_len[1]; };
struct mt76_queue {
    struct airoha_npu_rx_dma_desc *desc;
    struct mt76_queue_entry *entry;
    int tail, queued, ndesc, buf_size, pending, lock;
    struct sk_buff *rx_head;
    void *page_pool;
};
enum mt76_rxq_id { RXQ };
struct napi_struct { struct mt76_dev *dev; };
struct mt76_driver {
    void (*rx_skb)(struct mt76_dev *, enum mt76_rxq_id, struct sk_buff *, u32 *);
};
struct mt76_dev {
    void *dma_dev;
    struct napi_struct napi[1];
    struct mt76_queue q_rx[1];
    const struct mt76_driver *drv;
    struct { struct airoha_ppe_dev *ppe_dev; } mmio;
    bool active;
};
struct airoha_ppe_dev { unsigned int hits; };
static int rcu;
#define rcu_read_lock() assert(!rcu++)
#define rcu_read_unlock() assert(--rcu == 0)
#define rcu_dereference(p) (p)
#define skb_mac_header_was_set(skb) ((skb)->mac_set)
#define netif_is_any_bridge_port(dev) ((dev)->bridged)
#define mt76_npu_device_active(dev) ((dev)->active)
static void airoha_ppe_dev_check_skb(struct airoha_ppe_dev *ppe, struct sk_buff *skb,
                                      u16 hash, bool rx_wlan)
{
    assert(rcu && skb->dev && skb->mac_set && hash == 42 && rx_wlan);
    ppe->hits++;
}
#define spin_lock_bh(p) assert(!(*(p))++)
#define spin_unlock_bh(p) assert((*(p))-- == 1)
#define mt76_priv(p) (p)
static struct sk_buff *delivered;
static unsigned int completed;
static u32 info;
static void receive(struct mt76_dev *dev, enum mt76_rxq_id qid, struct sk_buff *skb, u32 *meta)
{
    assert(dev && qid == RXQ && !delivered && skb);
    delivered = skb;
    info = *meta;
}
static void mt76_rx_poll_complete(struct mt76_dev *dev, enum mt76_rxq_id qid,
                                  struct napi_struct *napi)
{
    assert(qid == RXQ && dev == napi->dev && delivered);
    completed++;
}
static struct page pages[SLOTS];
static struct airoha_npu_rx_dma_desc descriptors[SLOTS];
static struct mt76_queue_entry entries[SLOTS];
static struct sk_buff packet;
static int returned, synced, barriers;
static bool fail_alloc;

static void dma_rmb(void) { barriers++; }
static int page_pool_get_dma_dir(void *pool) { (void)pool; return 0; }
static void dma_sync_single_for_cpu(void *dev, uintptr_t addr, int len, int dir)
{ (void)dev; (void)addr; (void)len; (void)dir; synced++; }
static struct page *virt_to_head_page(void *buf) { return (struct page *)buf; }
static char *page_address(struct page *page) { return page->data; }
static void mt76_put_page_pool_buf(void *buf, bool direct)
{
    struct page *page = buf;
    (void)direct;
    assert(page >= pages && page < pages + SLOTS);
    assert(page->returned++ == 0);
    returned++;
}
static void dev_kfree_skb(struct sk_buff *skb)
{
    if (!skb)
        return;
    mt76_put_page_pool_buf(skb->head, false);
    for (int i = 0; i < skb->sh.nr_frags; i++)
        mt76_put_page_pool_buf(skb->sh.frags[i], false);
}
static struct sk_buff *napi_build_skb(void *buf, int size)
{
    (void)size;
    if (fail_alloc) return NULL;
    packet.head = buf;
    return &packet;
}
static void __skb_put(struct sk_buff *skb, int len) { skb->len += len; }
static void skb_reset_mac_header(struct sk_buff *skb) { (void)skb; }
static void skb_mark_for_recycle(struct sk_buff *skb) { (void)skb; }
static struct skb_shared_info *skb_shinfo(struct sk_buff *skb) { return &skb->sh; }
static void skb_add_rx_frag(struct sk_buff *skb, int n, struct page *page,
                           long offset, int len, int size)
{
    assert(n >= 0 && n < MAX_SKB_FRAGS && offset == 0);
    (void)size;
    skb->sh.frags[n] = page;
    skb->sh.nr_frags++;
    skb->len += len;
}
'''

CASES = r'''
static void test_ppe(void)
{
    struct airoha_ppe_dev ppe = {};
    struct mt76_dev mt = { .mmio.ppe_dev = &ppe, .active = true };
    struct wireless_dev wdev = { .iftype = NL80211_IFTYPE_STATION };
    struct net_device dev = { .ieee80211_ptr = &wdev };
    struct sk_buff skb = { .dev = &dev, .mac_set = true, .pkt_type = PACKET_HOST };

    wdev.netdev = &dev;
    /* Exercise the actual post-mac80211 callback, including byte order. */
#define CHECK(expected) do { \
    ppe.hits = 0; \
    mt76_npu_check_ppe(&mt, &skb, 42); \
    assert(!rcu && ppe.hits == (expected)); \
} while (0)
    skb.protocol = htons(ETH_P_IP); CHECK(1);
    skb.protocol = htons(ETH_P_IPV6); CHECK(1);
    skb.protocol = htons(ETH_P_PAE); CHECK(0);
    skb.protocol = htons(ETH_P_8021Q); CHECK(0);
    skb.protocol = htons(ETH_P_IP);
    skb.pkt_type = PACKET_OTHERHOST; CHECK(0);
    skb.pkt_type = PACKET_MULTICAST; CHECK(0);
    skb.pkt_type = PACKET_BROADCAST; CHECK(0);
    skb.pkt_type = PACKET_HOST;
    wdev.use_4addr = true; CHECK(0);
    wdev.use_4addr = false;
    dev.bridged = true; CHECK(0);
    dev.bridged = false;
    wdev.iftype = NL80211_IFTYPE_P2P_CLIENT; CHECK(0);
    wdev.iftype = NL80211_IFTYPE_MESH_POINT; CHECK(0);

    /* AP and VLAN bridge forwarding must still see non-local unicast. */
    skb.pkt_type = PACKET_OTHERHOST;
    dev.bridged = true;
    wdev.iftype = NL80211_IFTYPE_AP; CHECK(1);
    skb.pkt_type = PACKET_MULTICAST; CHECK(0);
    skb.pkt_type = PACKET_OTHERHOST;
    wdev.iftype = NL80211_IFTYPE_AP_VLAN; CHECK(1);
    skb.pkt_type = PACKET_BROADCAST; CHECK(0);
    skb.pkt_type = PACKET_HOST; CHECK(1);
    wdev.netdev = NULL; CHECK(0);
    wdev.netdev = &dev;
    mt.active = false; CHECK(0);
    mt.active = true;
    mt.mmio.ppe_dev = NULL; CHECK(0);
    mt.mmio.ppe_dev = &ppe;
    skb.mac_set = false; CHECK(0);
    skb.mac_set = true;
    dev.ieee80211_ptr = NULL; CHECK(0);
    skb.dev = NULL; CHECK(0);
#undef CHECK
    puts("NPU RX: routed STA and AP/VLAN PPE admission passed");
}

static struct mt76_queue setup(int tail, int count)
{
    memset(pages, 0, sizeof(pages));
    memset(&packet, 0, sizeof(packet));
    returned = synced = barriers = 0;
    fail_alloc = false;
    delivered = NULL;
    completed = 0;
    for (int i = 0; i < SLOTS; i++) {
        entries[i] = (struct mt76_queue_entry){
            .buf = pages[i].data, .dma_addr = { (uintptr_t)&pages[i] },
            .dma_len = { 1800 }
        };
        descriptors[i] = (struct airoha_npu_rx_dma_desc){
            .ctrl = NPU_RX_DMA_DESC_DONE_MASK | 64, .info = 0x1000U + i
        };
    }
    descriptors[tail].info = count;
    return (struct mt76_queue){
        .desc = descriptors, .entry = entries, .tail = tail,
        .queued = SLOTS - 1, .ndesc = SLOTS, .buf_size = 2048
    };
}

int main(void)
{
    const struct mt76_driver drv = { .rx_skb = receive };
    struct mt76_dev dev = { .drv = &drv };
    struct mt76_queue *q = &dev.q_rx[RXQ];
    struct napi_struct *napi = &dev.napi[RXQ];
    unsigned int cases = 0;

    test_ppe();
    napi->dev = &dev;
    for (int tail = 0; tail < SLOTS; tail++) {
        for (int count = 0; count <= SLOTS; count++) {
            int frames = count ? count : 1;
            for (int oom = 0; oom < 2; oom++) {
                *q = setup(tail, count);
                fail_alloc = oom;
                int ret = mt76_npu_rx_process_entry(napi);
                if (frames == SLOTS) {
                    /* One slot is reserved. Refill it to finish the batch. */
                    assert(ret == -EBUSY && q->pending == 1 && !q->queued);
                    assert(!delivered && synced == SLOTS - 1);
                    q->queued = 1;
                    ret = mt76_npu_rx_process_entry(napi);
                }
                assert(!ret && !q->rx_head && !q->pending);
                assert(q->tail == (tail + frames) % SLOTS);
                assert(q->queued == (frames == SLOTS ? 0 : SLOTS - 1 - frames));
                assert(synced == frames && barriers == frames);
                for (int i = 0; i < frames; i++)
                    assert(!q->entry[(tail + i) % SLOTS].buf);
                if (oom || frames > MAX_SKB_FRAGS + 1) {
                    assert(!delivered && !completed && returned == frames);
                } else {
                    assert(delivered && completed == 1 && !returned);
                    assert(delivered->len == (unsigned int)frames * 64);
                    assert(delivered->sh.nr_frags == frames - 1);
                    assert(delivered->head == &pages[tail]);
                    for (int i = 1; i < frames; i++)
                        assert(delivered->sh.frags[i - 1] == &pages[(tail + i) % SLOTS]);
                    assert(info == descriptors[(tail + frames - 1) % SLOTS].info);
                    dev_kfree_skb(delivered);
                }
                mt76_npu_queue_cleanup(&dev, q);
                assert(returned == (frames == SLOTS ? SLOTS : SLOTS - 1));
                cases++;
            }
        }
        for (int mode = 0; mode < 4; mode++) {
            *q = setup(tail, 3);
            int split = mode < 2 ? 0 : 2;
            int pause = (tail + split) % SLOTS;
            if (mode & 1)
                descriptors[pause].ctrl = 64;
            else
                q->queued = split;
            assert(mt76_npu_rx_process_entry(napi) == -EBUSY);
            assert(!delivered && !completed && !returned);
            assert(q->tail == pause && synced == split && barriers == split);
            assert(q->pending == (split ? 1 : 0) && !!q->rx_head == !!split);
            descriptors[pause].ctrl |= NPU_RX_DMA_DESC_DONE_MASK;
            q->queued = SLOTS - 1 - split;
            assert(!mt76_npu_rx_process_entry(napi));
            assert(!q->pending && !q->rx_head && delivered && completed == 1);
            assert(synced == 3 && delivered->len == 192);
            assert(info == descriptors[(tail + 2) % SLOTS].info);
            dev_kfree_skb(delivered);
            mt76_npu_queue_cleanup(&dev, q);
            assert(returned == SLOTS - 1);
            cases++;
        }

        /* A reset during a partial transfer must release the entire ring. */
        *q = setup(tail, 3);
        descriptors[(tail + 2) % SLOTS].ctrl = 64;
        assert(mt76_npu_rx_process_entry(napi) == -EBUSY && q->rx_head);
        mt76_npu_queue_cleanup(&dev, q);
        assert(!q->rx_head && !q->pending && !q->queued && !q->lock);
        assert(returned == SLOTS - 1 && !delivered);
        cases++;

        for (int slot = 0; slot < 3; slot++) {
            for (int mode = 0; mode < 2; mode++) {
                *q = setup(tail, 3);
                descriptors[(tail + slot) % SLOTS].ctrl =
                    NPU_RX_DMA_DESC_DONE_MASK | (mode ? 1801 : 0);
                assert(!mt76_npu_rx_process_entry(napi));
                assert(!delivered && !completed && returned == 3);
                assert(!q->rx_head && !q->pending && synced == 3);
                mt76_npu_queue_cleanup(&dev, q);
                assert(returned == SLOTS - 1);
                cases++;
            }
        }
    }
    printf("NPU RX: %u ownership/wrap/OOM/partial/reset cases passed (MAX_SKB_FRAGS=%d)\n",
           cases, MAX_SKB_FRAGS);
}
'''


DELIVERY_STUBS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
typedef uint16_t u16;
struct mt76_dev { bool rx_lock; };
struct mt76_rx_status { unsigned flag; u16 npu_foe; };
struct list_head { struct list_head *prev; struct sk_buff *first; };
struct sk_buff {
    struct list_head list;
    struct sk_buff *next, *frag_list, *replacement;
    struct mt76_rx_status cb[1];
    bool drop, more;
};
struct sk_buff_head { struct sk_buff *first; };
struct ieee80211_hw;
struct ieee80211_sta;
struct napi_struct { int dummy; };
#define RX_FLAG_ONLY_MONITOR 1
#define RX_FLAG_8023 2
#define RX_FLAG_AMSDU_MORE 4
#define IEEE80211_SKB_RXCB(s) ((s)->cb)
#define spin_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define spin_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#define skb_shinfo(s) (s)
#define dev_kfree_skb(s) assert(false)
#define mt76_check_ccmp_pn(s) assert(dev->rx_lock)
#define LIST_HEAD(h) struct list_head h = {}
#define list_last_entry(h, type, m) ((type *)(h)->prev)
#define list_for_each_entry(s, h, m) for (s = (h)->first; s; s = s->next)
#define list_for_each_entry_safe(s, tmp, h, m) \
    for (s = (h)->first; s && ((tmp = s->next), true); s = tmp)
#define skb_list_del_init(s) ((s)->next = NULL)
static struct sk_buff *__skb_dequeue(struct sk_buff_head *q)
{
    struct sk_buff *s = q->first;
    if (s) {
        q->first = s->next;
        s->next = NULL;
    }
    return s;
}

static struct sk_buff frames[6];
static int checked, delivered;
static void mt76_rx_convert(struct mt76_dev *dev, struct sk_buff *s,
                             struct ieee80211_hw **hw, struct ieee80211_sta **sta)
{
    assert(dev->rx_lock);
    *hw = NULL;
    *sta = NULL;
    s->cb->npu_foe = 0;
}
static void ieee80211_rx_list(struct ieee80211_hw *hw, struct ieee80211_sta *sta,
                              struct sk_buff *s, struct list_head *h)
{
    assert(!hw && !sta && !!(s->cb->flag & RX_FLAG_AMSDU_MORE) == s->more);
    if (s->drop)
        return;
    if (s->replacement)
        s = s->replacement;
    *s->cb = (struct mt76_rx_status){};
    if (h->prev)
        list_last_entry(h, struct sk_buff, list)->next = s;
    else
        h->first = s;
    h->prev = &s->list;
}
#ifdef CONFIG_MT76_NPU
static void mt76_npu_check_ppe(struct mt76_dev *dev, struct sk_buff *s, u16 slot)
{
    assert(!dev->rx_lock);
    assert(!delivered && !s->cb->npu_foe);
    assert((checked == 0 && s == frames && slot == 0) ||
           (checked == 1 && s == frames + 1 && slot == 10) ||
           (checked == 2 && s == frames + 4 && slot == 42));
    checked++;
}
#endif
static void napi_gro_receive(struct napi_struct *napi, struct sk_buff *s)
{
    static const int order[] = {0, 1, 5, 4};
    assert(napi && delivered < 4 && s == frames + order[delivered]);
    assert(!s->cb->npu_foe);
    delivered++;
}
static void netif_receive_skb_list(struct list_head *h)
{
    struct sk_buff *s;
    struct napi_struct napi;
    list_for_each_entry(s, h, list)
        napi_gro_receive(&napi, s);
}
'''

DELIVERY_CASES = r'''
int main(void)
{
    for (int mode = 0; mode < 4; mode++) {
        bool use_napi = mode & 1, learn = mode & 2;
        struct mt76_dev dev = {};
        struct napi_struct napi;
        struct sk_buff_head q = { frames };

        /* A-MSDU, drop, replacement skb, then an unaggregated frame. */
        for (int i = 0; i < 6; i++)
            frames[i] = (struct sk_buff){ .cb[0].npu_foe = 43 };
        frames[0].cb->npu_foe = learn ? 1 : 0;
        frames[0].frag_list = frames + 1;
        frames[0].more = true;
        frames[1].cb->npu_foe = learn ? 11 : 0;
        frames[4].cb->npu_foe = learn ? 43 : 0;
        frames[0].next = frames + 2;
        frames[2].drop = true;
        frames[2].next = frames + 3;
        frames[3].replacement = frames + 5;
        frames[3].next = frames + 4;
        checked = delivered = 0;
        mt76_rx_complete(&dev, &q, use_napi ? &napi : NULL);
        assert(!q.first && !dev.rx_lock && delivered == 4);
#ifdef CONFIG_MT76_NPU
        assert(checked == (learn ? 3 : 0));
#else
        assert(!checked);
#endif
    }
#ifdef CONFIG_MT76_NPU
    puts("MT76 RX: delivery, FOE slot lifetime and lock ordering passed");
#else
    puts("MT76 RX: delivery without NPU support passed");
#endif
}
'''


def test_delivery(root, work):
    source = (root / 'mac80211.c').read_text()
    start = source.index('static void mt76_rx_deliver(')
    end = source.index('void mt76_rx_poll_complete(', start)
    harness = work / 'delivery.c'
    harness.write_text(DELIVERY_STUBS + source[start:end] + DELIVERY_CASES)
    for flags in ([], ['-DCONFIG_MT76_NPU']):
        binary = work / 'delivery'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                        '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                        *flags, str(harness), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


PROBE_STUBS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#define MT_RXQ_NPU0 0
#define MT_RXQ_NPU1 1
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define lockdep_is_held(m) (*(m))
#define rcu_dereference_protected(p, c) (assert(c), (p))
#define dev_warn(dev, msg) ((void)(dev))
struct napi_struct { void *dev; bool disabled; };
struct mt76_queue { bool npu_irq_registered; void *page_pool; int ndesc; };
struct airoha_npu { int irqs[2]; };
struct mt76_dev {
    int mutex;
    struct { struct airoha_npu *npu; } mmio;
    struct mt76_queue q_rx[2];
    struct napi_struct napi[3];
    void *dev;
};
struct mt7996_dev { struct mt76_dev mt76; };
static int failure, step, stopped, released, destroyed;
static void mutex_lock(int *m) { assert(!(*m)++); }
static void mutex_unlock(int *m) { assert((*m)-- == 1); }
static int action(struct mt7996_dev *d) { assert(d->mt76.mutex); return ++step == failure ? -5 : 0; }
#define mt7996_mcu_set_eeprom action
#define mt7996_txbf_init action
#define mt7996_mcu_set_dup_wtbl action
static void mt7996_mac_init(struct mt7996_dev *d) { assert(d->mt76.mutex && step == 1); }
static int mt7996_npu_hw_stop(struct mt7996_dev *d) { assert(!d->mt76.mutex); stopped++; return 0; }
static void airoha_npu_wlan_disable_irq(struct airoha_npu *npu, int i) { assert(npu && i == 0); }
static void devm_free_irq(void *dev, int irq, struct mt76_queue *q)
{ assert(dev && irq == 1 && !q->npu_irq_registered); released++; }
static void napi_disable(struct napi_struct *napi) { assert(napi->dev && !napi->disabled); napi->disabled = true; }
static void netif_napi_del(struct napi_struct *napi) { assert(napi->disabled); /* Linux leaves dev set. */ }
static void mt76_npu_queue_cleanup(struct mt76_dev *d, struct mt76_queue *q)
{ assert(d->mutex && q->ndesc == 4); }
static void page_pool_destroy(void *pool) { assert(pool); destroyed++; }
'''

PROBE_CASES = r'''
int main(void)
{
    for (failure = 0; failure <= 3; failure++) {
        struct airoha_npu npu = { .irqs = {1, 2} };
        struct mt7996_dev d = { .mt76 = { .mmio.npu = &npu, .dev = &npu } };
        struct mt76_dev *m = &d.mt76;
        m->q_rx[0] = (struct mt76_queue){ true, &npu, 4 };
        m->napi[0].dev = &npu;
        m->napi[2].dev = &npu;
        step = stopped = released = destroyed = 0;
        assert(probe(&d) == (failure ? -5 : 0));
        assert(step == (failure ? failure : 3));
        assert(stopped == !!failure && released == !!failure && destroyed == !!failure);
        if (failure) {
            assert(!m->napi[0].dev && m->napi[2].disabled);
            mt76_npu_rx_queues_deinit(m);
            assert(released == 1 && destroyed == 1);
        }
    }
    puts("MT7996 probe: init failure ordering and NPU RX cleanup passed");
}
'''


def test_probe_unwind(root, work):
    for path in (root / 'mt7996').iterdir():
        if path.suffix in ('.c', '.h'):
            assert not re.search(r'\b(?:init_work|mt7996_init_work)\b', path.read_text()), (
                f'{path}: synchronous initialization must not refer to removed init_work'
            )
    source = (root / 'mt7996/init.c').read_text().split('int mt7996_register_device(', 1)[1]
    begin = source.index('	mutex_lock(&dev->mt76.mutex);')
    init = source[begin:source.index('\n	ret = mt76_register_device', begin)]
    unwind = source[source.index('\nstop_npu:'):source.index('\nvoid mt7996_unregister_device')]
    npu = (root / 'npu.c').read_text()
    cleanup = npu[npu.index('void mt76_npu_rx_queues_deinit('):npu.index('EXPORT_SYMBOL_GPL(mt76_npu_rx_queues_deinit)')]
    dma = (root / 'mt7996/dma.c').read_text()
    disable = dma[dma.index('void mt7996_dma_rx_napi_disable('):dma.index('void mt7996_dma_cleanup(')]
    glue = '''
static void mt7996_stop_hardware(struct mt7996_dev *d)
{
    assert(stopped == 1);
    mt7996_dma_rx_napi_disable(d);
    assert(released == 1 && destroyed == 1);
}
static int probe(struct mt7996_dev *dev)
{
    int ret;
'''
    harness = work / 'probe.c'
    harness.write_text(PROBE_STUBS + cleanup + disable + glue + init + '\n\treturn 0;\n' + unwind + PROBE_CASES)
    binary = work / 'probe'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-sign-compare', '-Wno-unused-label',
                    str(harness), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    root = pathlib.Path(sys.argv[1])
    source = (root / 'npu.c').read_text()
    start = source.index('void mt76_npu_queue_cleanup(')
    end = source.index('\nvoid mt76_npu_rx_info(', start)
    ppe = source.index('void mt76_npu_check_ppe(', end)
    ppe_end = source.index('EXPORT_SYMBOL_GPL(mt76_npu_check_ppe)', ppe)
    with tempfile.TemporaryDirectory(prefix='mt76-npu-rx-') as directory:
        work = pathlib.Path(directory)
        test_probe_unwind(root, work)
        test_delivery(root, work)
        harness = work / 'rx.c'
        harness.write_text(STUBS + source[start:end] + source[ppe:ppe_end] + CASES)
        for fragments in (2, 17):
            binary = work / f'rx-{fragments}'
            subprocess.run([
                'cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                '-Wno-sign-compare', '-Wno-unused-function',
                '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                f'-DMAX_SKB_FRAGS={fragments}', str(harness), '-o', str(binary)
            ], check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
