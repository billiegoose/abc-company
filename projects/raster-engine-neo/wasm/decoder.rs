#![no_std]
use core::ptr;

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! { core::arch::wasm32::unreachable() }

#[no_mangle]
pub unsafe extern "C" fn decode_frame(words: *const u32, offsets: *const u32, row_ids: *const u32, pixels: *mut u8, width: u32, height: u32) {
    for y in 0..height as usize {
        let row = *row_ids.add(y) as usize;
        let mut out = pixels.add(y * width as usize);
        let (mut fg, mut bg) = (0u32, 0u32);
        for i in *offsets.add(row)..*offsets.add(row + 1) {
            let w = *words.add(i as usize);
            match w >> 30 {
                0 => { ptr::write_unaligned(out.cast::<u32>(), w); out = out.add(4); }
                1 => {
                    let mut n = (w >> 8) & 65535;
                    let color = w & 255;
                    let packed = color * 0x01010101;
                    while n >= 4 { ptr::write_unaligned(out.cast::<u32>(), packed); out = out.add(4); n -= 4; }
                    while n > 0 { *out = color as u8; out = out.add(1); n -= 1; }
                }
                2 => { fg = (w >> 8) & 255; bg = w & 255; }
                _ => {
                    for j in 0..((w >> 24) & 63) {
                        *out = (bg ^ (0u32.wrapping_sub((w >> j) & 1) & (fg ^ bg))) as u8;
                        out = out.add(1);
                    }
                }
            }
        }
    }
}
