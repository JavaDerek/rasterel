//! One active PAL field per buffer. Split mode combines two PAL library outputs.
use ntsc_rs::{
    Context, NtscEffect, YiqView,
    settings::standard::{ChromaDemodulationFilter, LumaLowpass, UseField, VideoStandard},
    yiq_fielding::{BlitInfo, DeinterlaceMode, Rgbx, YiqField},
};
use std::io::{self, Read, Write};

// The PAL core uses equal 1.3 MHz bandwidths but compensates two and four
// samples respectively at both ends. The measured differential advance is
// four samples. Centre U and V on their midpoint without filtering Y.
fn centre_chroma(uv: &mut YiqView, amount: f32) {
    let (s, c) = 33_f32.to_radians().sin_cos();
    let mut row = [(0., 0.); 924];
    for (i, q) in uv.i.chunks_exact_mut(924).zip(uv.q.chunks_exact_mut(924)) {
        for x in 0..924 {
            row[x] = (c * q[x] - s * i[x], c * i[x] + s * q[x]);
        }
        for x in 0..924_usize {
            let u = row[(x + 2).min(923)].0;
            let v = row[x.saturating_sub(2)].1;
            i[x] += amount * (c * v - s * u - i[x]);
            q[x] += amount * (c * u + s * v - q[x]);
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let mut effect = NtscEffect::default();
    effect.video_standard = VideoStandard::Pal;
    effect.use_field = UseField::Both;
    effect.pal_delay_line = args.next().ok_or("expected delay line")?.parse()?;
    effect.chroma_phase_error = args.next().ok_or("expected phase in turns")?.parse()?;
    let decoder = args.next();
    effect.chroma_demodulation = match decoder.as_deref() {
        Some("comb") => ChromaDemodulationFilter::TwoLineComb,
        Some("single-notch" | "split") => {
            // A second identical luma notch at the encoder costs horizontal detail.
            effect.input_luma_filter = LumaLowpass::None;
            ChromaDemodulationFilter::Notch
        }
        Some("notch") => ChromaDemodulationFilter::Notch,
        _ => return Err("expected comb, notch, single-notch or split".into()),
    };
    let mix: f32 = args.next().as_deref().unwrap_or("0").parse()?;
    if !(0.0..=1.0).contains(&mix) {
        return Err("comb mix must be in 0..1".into());
    }
    let reduction: f32 = args.next().as_deref().unwrap_or("0").parse()?;
    let carrier: f32 = args.next().as_deref().unwrap_or("0").parse()?;
    let align: f32 = args.next().as_deref().unwrap_or("0").parse()?;
    if !(0.0..=1.0).contains(&align) {
        return Err("chroma alignment must be in 0..1".into());
    }
    if !(0.0..=1.0).contains(&reduction)
        || !(0.0..=1.0).contains(&carrier)
        || (mix != 0.0 && (reduction != 0.0 || carrier != 0.0))
    {
        return Err("crosstalk reduction must be in 0..1 and needs unmixed luma".into());
    }
    effect.composite_sharpening = 0.0;
    effect.luma_smear = 0.0;
    effect.snow_intensity = 0.0;
    effect.chroma_phase_noise_intensity = 0.0;

    effect.composite_noise.enabled = false;
    effect.luma_noise.enabled = false;
    effect.chroma_noise.enabled = false;
    effect.head_switching.enabled = false;
    effect.tracking_noise.enabled = false;
    effect.vhs_settings.enabled = false;
    effect.ringing.enabled = false;
    effect.scale.enabled = false;

    let ctx = Context::new();
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut field = vec![0u8; 924 * 288 * 4];
    // Split decoding uses the same field, time and carrier for both paths.
    // Keep the original comb's colour planes, and optionally mix its vertically
    // averaged Y. The library exposes complete paths, not individual filters.
    let size = (924, 288);
    let blit = || BlitInfo::from_full_frame(size.0, size.1, size.0 * 4);
    let mut split = (decoder.as_deref() == Some("split")).then(|| {
        let mut colour = effect.clone();
        colour.input_luma_filter = LumaLowpass::Notch;
        colour.chroma_demodulation = ChromaDemodulationFilter::TwoLineComb;
        let buf = || vec![0.; YiqView::buf_length_for(size, YiqField::Both)];
        (colour, buf(), buf())
    });
    for number in 0.. {
        if input.read(&mut field[..1])? == 0 {
            break;
        }
        input.read_exact(&mut field[1..])?;
        if let Some((colour, first, second)) = &mut split {
            let mut y = YiqView::from_parts(first, size, YiqField::Both);
            let mut uv = YiqView::from_parts(second, size, YiqField::Both);
            y.set_from_strided_buffer::<Rgbx, u8, _>(&ctx, &field, blit(), ());
            uv.y.copy_from_slice(y.y);
            // The colour pass is linear. Attenuate only the luma that can
            // leak into demodulated colour. The independent Y pass below
            // retains its full bandwidth, carrier, level and field phase.
            if reduction != 0.0 {
                for sample in uv.y.iter_mut() {
                    *sample *= 1.0 - reduction;
                }
            }
            uv.i.copy_from_slice(y.i);
            uv.q.copy_from_slice(y.q);
            // Independently limit PAL carrier residue in the luma path.
            // Only this path sees the change, after copying the colour inputs.
            if carrier != 0.0 {
                for sample in y.i.iter_mut().chain(y.q.iter_mut()) {
                    *sample *= 1.0 - carrier;
                }
            }
            effect.apply_effect_to_yiq(&ctx, &mut y, number, [1., 1.]);
            colour.apply_effect_to_yiq(&ctx, &mut uv, number, [1., 1.]);
            if align != 0.0 {
                centre_chroma(&mut uv, align);
            }
            if mix == 0.0 {
                uv.y.copy_from_slice(y.y);
            } else {
                for (comb, notch) in uv.y.iter_mut().zip(y.y.iter()) {
                    *comb = *comb * mix + *notch * (1.0 - mix);
                }
            }
            uv.write_to_strided_buffer::<Rgbx, u8, _>(
                &ctx,
                &mut field,
                blit(),
                DeinterlaceMode::Skip,
                (),
            );
        } else {
            effect.apply_effect_to_buffer::<Rgbx, u8>(&ctx, size, &mut field, number, [1., 1.]);
        }
        output.write_all(&field)?;
    }
    output.flush()?;
    Ok(())
}
