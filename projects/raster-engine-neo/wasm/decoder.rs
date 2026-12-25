#![no_std]
use core::ptr;
#[cfg(target_feature = "simd128")]
use core::arch::wasm32::*;

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! { core::arch::wasm32::unreachable() }

#[no_mangle]
pub unsafe extern "C" fn decode_frame(words: *const u32, offsets: *const u32, row_ids: *const u32, pixels: *mut u8, width: u32, height: u32) {
    for y in 0..height as usize {
        let row = *row_ids.add(y) as usize;
        let mut out = pixels.add(y * width as usize);
        let (mut fg, mut bg) = (0u32, 0u32);
        let mut i = *offsets.add(row);
        let end = *offsets.add(row + 1);
        while i < end {
            let w = *words.add(i as usize);
            i += 1;
            match w >> 30 {
                0 => {
                    #[cfg(target_feature = "simd128")]
                    if end - i >= 3 {
                        let next = v128_load(words.add((i-1) as usize).cast());
                        if v128_any_true(v128_and(next,u32x4_splat(0xc0000000))) == false {
                            v128_store(out.cast(),next); out=out.add(16); i+=3; continue;
                        }
                    }
                    ptr::write_unaligned(out.cast::<u32>(), w); out = out.add(4);
                }
                1 => {
                    let mut n = (w >> 8) & 65535;
                    let color = w & 255;
                    let packed = color * 0x01010101;
                    #[cfg(target_feature = "simd128")]
                    {
                        let v = u8x16_splat(color as u8);
                        while n >= 16 { v128_store(out.cast(), v); out = out.add(16); n -= 16; }
                    }
                    while n >= 4 { ptr::write_unaligned(out.cast::<u32>(), packed); out = out.add(4); n -= 4; }
                    while n > 0 { *out = color as u8; out = out.add(1); n -= 1; }
                }
                2 => {
                    fg = (w >> 8) & 255; bg = w & 255;

                }
                _ => {
                    let n = (w >> 24) & 63;
                    let mut j = 0;
                    #[cfg(target_feature = "simd128")]
                    {
                        let bits = u8x16(1,2,4,8,16,32,64,128,1,2,4,8,16,32,64,128);
                        let fg_vec = u8x16_splat(fg as u8);
                        let bg_vec = u8x16_splat(bg as u8);
                        // A valid MASK has at most 24 pixels. Expand the first
                        // sixteen bits once, then the final byte if necessary.
                        if n >= 8 {
                            let pair = u16x8_splat(w as u16);
                            let expanded = i8x16_shuffle::<0,0,0,0,0,0,0,0,1,1,1,1,1,1,1,1>(pair,pair);
                            let selected = v128_bitselect(fg_vec,bg_vec,u8x16_eq(v128_and(expanded,bits),bits));
                            if n >= 16 {
                                v128_store(out.cast(),selected); out=out.add(16); j=16;
                                if n == 24 {
                                    let last=u8x16_splat((w>>16) as u8);
                                    let selected=v128_bitselect(fg_vec,bg_vec,u8x16_eq(v128_and(last,bits),bits));
                                    ptr::write_unaligned(out.cast::<u64>(),u64x2_extract_lane::<0>(selected)); out=out.add(8); j=24;
                                }
                            } else {
                                ptr::write_unaligned(out.cast::<u64>(),u64x2_extract_lane::<0>(selected)); out=out.add(8); j=8;
                            }
                        }
                    }
                    while j < n {
                        *out = (bg ^ (0u32.wrapping_sub((w >> j) & 1) & (fg ^ bg))) as u8;
                        out = out.add(1);
                        j += 1;
                    }
                }
            }
        }
    }
}
