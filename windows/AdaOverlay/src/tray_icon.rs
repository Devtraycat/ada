//! Programmatic Spirit Fox-Kitten HICON generator for the Windows System Tray & App Window.
//! Zero external .ico file needed at runtime — matches Ada's macOS AppIcon visual design!

#[cfg(windows)]
mod platform {
    use std::mem::size_of;

    use windows::Win32::Graphics::Gdi::{
        CreateBitmap, CreateDIBSection, DeleteObject, GetDC, ReleaseDC, BITMAPINFO,
        BITMAPINFOHEADER, BI_RGB, DIB_RGB_COLORS,
    };
    use windows::Win32::UI::WindowsAndMessaging::{CreateIconIndirect, HICON, ICONINFO};

    pub fn create_fox_tray_icon() -> Option<HICON> {
        let size: i32 = 32;
        let mut pixels = vec![0u8; (size * size * 4) as usize]; // BGRA premultiplied

        for y in 0..size {
            for x in 0..size {
                let u = ((x as f32) + 0.5) / (size as f32);
                let v = ((y as f32) + 0.5) / (size as f32); // 0=top, 1=bottom
                let (r, g, b, a) = sample_fox_icon(u, v);
                let idx = ((y * size + x) * 4) as usize;
                pixels[idx] = (b * 255.0).clamp(0.0, 255.0) as u8;
                pixels[idx + 1] = (g * 255.0).clamp(0.0, 255.0) as u8;
                pixels[idx + 2] = (r * 255.0).clamp(0.0, 255.0) as u8;
                pixels[idx + 3] = (a * 255.0).clamp(0.0, 255.0) as u8;
            }
        }

        unsafe {
            let mut bmi = BITMAPINFO::default();
            bmi.bmiHeader = BITMAPINFOHEADER {
                biSize: size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: size,
                biHeight: -size, // top-down
                biPlanes: 1,
                biBitCount: 32,
                biCompression: BI_RGB.0,
                ..Default::default()
            };
            let hdc = GetDC(None);
            let mut bits: *mut core::ffi::c_void = std::ptr::null_mut();
            let hbm_color = CreateDIBSection(Some(hdc), &bmi, DIB_RGB_COLORS, &mut bits, None, 0).ok()?;
            ReleaseDC(None, hdc);
            if !bits.is_null() {
                std::ptr::copy_nonoverlapping(pixels.as_ptr(), bits as *mut u8, pixels.len());
            }
            let mask_bytes = vec![0u8; ((size * size) / 8) as usize];
            let hbm_mask = CreateBitmap(size, size, 1, 1, Some(mask_bytes.as_ptr() as *const core::ffi::c_void));
            let icon_info = ICONINFO {
                fIcon: true.into(),
                xHotspot: 0,
                yHotspot: 0,
                hbmMask: hbm_mask,
                hbmColor: hbm_color,
            };
            let hicon = CreateIconIndirect(&icon_info).ok();
            let _ = DeleteObject(hbm_color.into());
            let _ = DeleteObject(hbm_mask.into());
            hicon
        }
    }

    fn sample_fox_icon(u: f32, v: f32) -> (f32, f32, f32, f32) {
        // Rounded squircle backdrop
        let cx = (u - 0.5).abs();
        let cy = (v - 0.5).abs();
        let rad = 0.22;
        let qx = (cx - (0.46 - rad)).max(0.0);
        let qy = (cy - (0.46 - rad)).max(0.0);
        let sd = (qx * qx + qy * qy).sqrt() - rad;
        if sd > 0.02 {
            return (0.0, 0.0, 0.0, 0.0);
        }
        let bg_alpha = (1.0 - (sd / 0.02).clamp(0.0, 1.0)).clamp(0.0, 1.0);

        // Glacial midnight-to-cyan backdrop gradient
        let mut r = 0.08 + 0.14 * v;
        let mut g = 0.16 + 0.36 * v;
        let mut b = 0.30 + 0.42 * v;

        // Soft spirit aura glow
        let d_aura = ((u - 0.5).powi(2) + (v - 0.54).powi(2)).sqrt();
        let aura = (1.0 - (d_aura / 0.38).min(1.0)).powi(2) * 0.42;
        r += 0.45 * aura;
        g += 0.88 * aura;
        b += 1.00 * aura;

        // Pointed fox ears (left & right)
        let ax = (u - 0.5).abs();
        let in_ear = v >= 0.13 && v <= 0.48 && ax >= 0.08 + (0.48 - v) * 0.28 && ax <= 0.34 - (0.48 - v) * 0.18;
        let in_inner_ear = v >= 0.19 && v <= 0.45 && ax >= 0.12 + (0.45 - v) * 0.25 && ax <= 0.28 - (0.45 - v) * 0.20;
        if in_ear {
            r = 0.97;
            g = 0.99;
            b = 1.00;
        }
        if in_inner_ear {
            r = 0.95;
            g = 0.74;
            b = 0.84;
        }

        // Rounded fox-kitten head
        let hd = ((u - 0.5) / 0.30).powi(2) + ((v - 0.57) / 0.25).powi(2);
        if hd <= 1.0 {
            r = 0.98;
            g = 0.995;
            b = 1.00;
        }

        // Forehead cyan spirit diamond
        if (u - 0.5).abs() + (v - 0.43).abs() < 0.055 {
            r = 0.42;
            g = 0.92;
            b = 1.00;
        }

        // Bright cyan anime eyes
        for ex in [0.38f32, 0.62f32] {
            let ed = ((u - ex) / 0.068).powi(2) + ((v - 0.57) / 0.080).powi(2);
            if ed <= 1.0 {
                r = 0.08;
                g = 0.22;
                b = 0.44;
                if ((u - ex) / 0.052).powi(2) + ((v - 0.58) / 0.056).powi(2) <= 1.0 {
                    r = 0.18;
                    g = 0.80;
                    b = 0.98;
                }
                if ((u - (ex - 0.018)) / 0.022).powi(2) + ((v - 0.535) / 0.022).powi(2) <= 1.0 {
                    r = 1.0;
                    g = 1.0;
                    b = 1.0;
                }
            }
        }

        // Tiny rosy nose
        if ((u - 0.5) / 0.032).powi(2) + ((v - 0.66) / 0.022).powi(2) <= 1.0 {
            r = 0.92;
            g = 0.54;
            b = 0.68;
        }

        (r.min(1.0), g.min(1.0), b.min(1.0), bg_alpha)
    }
}

#[cfg(windows)]
pub use platform::create_fox_tray_icon;
