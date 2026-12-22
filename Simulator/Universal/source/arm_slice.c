/* ARM926 block accounting. Width is a property of the TB, not the slice.
   A trap midway through a block may charge its short unexecuted tail. */
typedef struct {
    int remaining;
    int (*stop)(void *);
    int (*read_reg)(void *, int, unsigned *);
    int cpsr;
} Slice;
__declspec(dllexport) void account(void *uc, unsigned long long pc,
                                   unsigned size, Slice *s) {
    (void)pc;
    if (s->remaining <= 0) {
        s->stop(uc);
        return;
    }
    unsigned psr=0;
    if (!size || size>65536 || s->read_reg(uc,s->cpsr,&psr)) {
        s->remaining--;
        return;
    }
    unsigned count = size >> ((psr & 32) ? 1 : 2);
    s->remaining -= count ? count : 1;
}