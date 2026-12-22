#include "gm_policy.h"
#include "gm_ram.h"
#include <assert.h>
#include <stdio.h>
int main(void){
    epass_boot_handoff_t h={.dram_mib=64,.soc_id=EPASS_SOC_SUNIV_F1C200S};
    gm_region a=gm_layout(&h,1);
    assert(a.mib==64&&a.dma==0x83000000&&a.end==0x84000000);
    assert(gm_layout(&h,0).mib==32 && gm_layout(NULL,1).mib==32);
    h.soc_id=EPASS_SOC_SUNIV_F1C100S;
    assert(gm_layout(&h,1).mib==32);
    h.dram_mib=32;a=gm_layout(&h,1);
    assert(a.mib==32&&a.dma==0x81600000&&a.end==0x82000000);
    for (unsigned eco=0;eco<=1;eco++){
        gm_policy p={.mhz=600,.last_event=0,.last_sample=1500};
        for(unsigned i=1;i<=4;i++){
            p.mhz=gm_choose(&p,1500+i*500,i*350,eco,false);
            assert(p.mhz==(i<4?600:eco?336:480));
        }
        assert(gm_choose(&p,3501,1401,eco,true)==600);
        p.last_event=3502;
        assert(gm_choose(&p,3503,1402,eco,false)==600);
        p.last_event=1;
        assert(gm_choose(&p,4000,1500,eco,false)==600);
        p.last_event=0xfffffff0;
        assert(gm_choose(&p,2,0,eco,false)==600);
    }
    puts("Gunmu profiles / invalid handoff / economy / load / USB / key / tick rollover PASS");
    return 0;
}
