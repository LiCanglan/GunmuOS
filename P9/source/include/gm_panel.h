#pragma once
#include "syscfg.h"

/* Legacy enum 0 ("laowu") is the a2.1 老王 profile. Values must retain
 * the binary ABI of all syscfg slots including 720p boards. */
#define GM_A21_FACTORY 0x41323100u
#define GM_A21_STAMP 0xa2u
/* Last byte of the existing settings record. A manual adjustment applies
 * to the same built-in package only, never to a newly selected brand. */
#define GM_PROFILE_TAG(lcd) ((uint8_t)(0x70u+(lcd)))
static inline uint32_t gm_panel_next(uint32_t board,uint32_t panel) {
    return (panel+1u)%(board==EPASS_BOARD_REV_0_3?3u:6u);
}
static inline uint32_t gm_panel_swap(uint32_t board,uint32_t panel,uint32_t manual) {
    if(board==EPASS_BOARD_REV_0_3 && panel<=EPASS_SCREEN_BOE){
        /* 0.3.1 HSD variant needs R/B exchanged on the combined output. */
        return panel==EPASS_SCREEN_LAOWU || panel==EPASS_SCREEN_HSD;
    }
    return manual;
}
static inline void gm_panel_set(syscfg_data_t *cfg,uint32_t panel) {
    cfg->screen_type=panel;
    cfg->swap_br=gm_panel_swap(cfg->board_rev,panel,cfg->swap_br);
}
/* The two CRC-protected bootctrl banks carry the physical panel as factory
 * fallback. A saved runtime setting takes priority. Import P1's panel without
 * carrying its erroneous default HSD swap flag over to P2. */
static inline void gm_panel_resolve(syscfg_data_t *cfg,uint32_t factory) {
    if(cfg->board_rev!=EPASS_BOARD_REV_0_3)return;
    unsigned p=cfg->screen_type;
    if((!cfg->seq || p>EPASS_SCREEN_BOE) && (factory&0xffffff00u)==GM_A21_FACTORY &&
       (factory&255u)<=EPASS_SCREEN_BOE) p=factory&255u;
    if(p>EPASS_SCREEN_BOE)p=EPASS_SCREEN_HSD;
    if(!cfg->seq || cfg->reserved[7]!=GM_A21_STAMP ||
       cfg->reserved[8]!=p || cfg->swap_br>1u)gm_panel_set(cfg,p);
}
static inline int gm_panel_file_value(const unsigned char *s,unsigned n) {
    if(n>=3 && s[0]==0xef && s[1]==0xbb && s[2]==0xbf){s+=3;n-=3;}
    if(n<1 || *s<'1' || *s>'3')return -1;
    int result=*s-'1';
    for(unsigned i=1;i<n;i++)
        if(s[i]!='\r' && s[i]!='\n' && s[i]!=' ' && s[i]!='\t')return -1;
    return result;
}
#ifndef EPASS_HOST_TEST
void gm_panel_configure(syscfg_data_t *cfg,uint32_t factory,bool card);
#ifdef GM_PANEL_IMPL
#include "ff.h"
/* Explicit TF rescue override. Do not erase or rewrite any user files. */
static inline bool gm_panel_override(syscfg_data_t *cfg,bool card) {
    if(!card || cfg->board_rev!=EPASS_BOARD_REV_0_3)return false;
    FIL f; unsigned char buf[16]; UINT n=0;
    if(f_open(&f,"0:/GM-LCD.TXT",FA_READ)!=FR_OK)return false;
    const FRESULT rc=f_read(&f,buf,sizeof buf,&n);
    f_close(&f);
    if(rc!=FR_OK || n>=sizeof buf)return false;
    int p=gm_panel_file_value(buf,n);
    if(p<0)return false;
    gm_panel_set(cfg,(uint32_t)p);
    return true;
}
#endif
#endif

