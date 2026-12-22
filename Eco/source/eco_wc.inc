/* Only enabled by the EPASS display controller after fbdev setup.
 * No handles, mappings, references, imports or framebuffer IDs are shared.
 * Retain exact WC allocations at final GEM release to avoid a new CMA
 * migration round between player processes. One controller on this board. */
static DEFINE_MUTEX(eco_wc_lock);
static struct drm_device *eco_owner;
static struct eco_slot {
	size_t size;
	void *cpu;
	dma_addr_t bus;
	bool active;
} eco_slots[] = {
	{ .size = PAGE_ALIGN(384 * 640 * 3 / 2) },
	{ .size = PAGE_ALIGN(360 * 640 * 4) },
	{ .size = PAGE_ALIGN(360 * 640 * 4) },
	{ .size = PAGE_ALIGN(360 * 640 * 2) },
	{ .size = PAGE_ALIGN(360 * 640 * 2) },
};

void eco_cma_lifetime(struct drm_device *drm, bool enable)
{
	int i;

	mutex_lock(&eco_wc_lock);
	if (enable && !eco_owner)
		eco_owner = drm;
	if (!enable && eco_owner == drm) {
		eco_owner = NULL;
		for (i = 0; i < ARRAY_SIZE(eco_slots); i++) {
			struct eco_slot *s = &eco_slots[i];

			/* Objects still referenced are freed by the standard path. */
			if (s->cpu && !s->active)
				dma_free_wc(drm->dev, s->size, s->cpu, s->bus);
			s->cpu = NULL;
			s->active = false;
		}
	}
	mutex_unlock(&eco_wc_lock);
}

static void *eco_alloc_wc(struct drm_device *drm, size_t size, dma_addr_t *bus)
{
	int i;
	struct eco_slot *slot = NULL;
	void *cpu = NULL;

	mutex_lock(&eco_wc_lock);
	if (drm == eco_owner) {
		for (i = 0; i < ARRAY_SIZE(eco_slots); i++) {
			struct eco_slot *s = &eco_slots[i];

			if (s->active || s->size != size)
				continue;
			slot = s;
			if (s->cpu)
				break;
		}
	}
	if (slot && slot->cpu) {
		slot->active = true;
		cpu = slot->cpu;
		*bus = slot->bus;
		mutex_unlock(&eco_wc_lock);
		memset(cpu, 0, size);
		dma_wmb();
		pr_info_once("EPASS:display backing reused\n");
		return cpu;
	}
	mutex_unlock(&eco_wc_lock);
	cpu = dma_alloc_wc(drm->dev, size, bus, GFP_KERNEL | __GFP_NOWARN);
	if (cpu && slot) {
		mutex_lock(&eco_wc_lock);
		if (drm == eco_owner && !slot->cpu) {
			slot->cpu = cpu;
			slot->bus = *bus;
			slot->active = true;
		}
		mutex_unlock(&eco_wc_lock);
	}
	return cpu;
}

static void eco_free_wc(struct drm_device *drm, size_t size, void *cpu, dma_addr_t bus)
{
	int i;

	mutex_lock(&eco_wc_lock);
	if (drm == eco_owner) {
		for (i = 0; i < ARRAY_SIZE(eco_slots); i++) {
			struct eco_slot *s = &eco_slots[i];

			if (s->active && s->cpu == cpu && s->size == size && s->bus == bus) {
				s->active = false;
				mutex_unlock(&eco_wc_lock);
				return;
			}
		}
	}
	mutex_unlock(&eco_wc_lock);
	dma_free_wc(drm->dev, size, cpu, bus);
}
