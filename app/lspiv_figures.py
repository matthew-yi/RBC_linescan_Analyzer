"""PNG diagnostics matching the panel layout of LSPIV_longscan_automate.m."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from lspiv import summarize


def export_figures(output, stem, lines, columns, points, diagnostics, *, pulse_rows=None):
    font = ImageFont.load_default(size=16)
    title_font = ImageFont.load_default(size=21)
    width = 1200

    def figure(title, height):
        image = Image.new('RGB', (width, height), 'white')
        draw = ImageDraw.Draw(image)
        draw.text((24, 15), title, fill='#262626', font=title_font)
        return image, draw

    def panel(draw, box, title, horizontal):
        x0, y0, x1, y1 = box
        draw.rectangle(box, outline='#262626')
        draw.text((x0, y0 - 22), title, fill='#262626', font=font)
        draw.text(((x0 + x1) / 2, y1 + 24), horizontal, anchor='mt', fill='#262626', font=font)

    def plot(draw, box, x, traces, mean=None):
        x0, y0, x1, y1 = box
        xmin, xmax = min(x), max(x)
        values = [v for ys, _, _ in traces for v in ys if np.isfinite(v)]
        if mean is not None:
            values.append(mean)
        ymin, ymax = (min(values), max(values)) if values else (0, 1)
        margin = (ymax - ymin) * .06 or max(abs(ymax) * .05, .01)
        ymin, ymax = ymin - margin, ymax + margin
        for index in range(6):
            fraction = index / 5
            yy = y1 - fraction * (y1 - y0)
            xx = x0 + fraction * (x1 - x0)
            draw.line((x0, yy, x1, yy), fill='#dedede' if 0 < index < 5 else '#262626')
            draw.line((xx, y0, xx, y1), fill='#dedede' if 0 < index < 5 else '#262626')
            draw.text((x0 - 6, yy), f'{ymin + fraction * (ymax - ymin):.3g}',
                      anchor='rm', fill='#262626', font=font)
            if xmin != xmax or index == 0:
                draw.text((xx, y1 + 4), f'{xmin + fraction * (xmax - xmin):.4g}',
                          anchor='mt', fill='#262626', font=font)
        if mean is not None:
            yy = y1 - (mean - ymin) / (ymax - ymin) * (y1 - y0)
            for xx in range(x0, x1, 12):
                draw.line((xx, yy, min(xx + 7, x1), yy), fill='black', width=2)
        for ys, color, style in traces:
            coordinates = [(x0 + (xx - xmin) / (xmax - xmin or 1) * (x1 - x0),
                            y1 - (yy - ymin) / (ymax - ymin) * (y1 - y0))
                           for xx, yy in zip(x, ys) if np.isfinite(yy)]
            if style == 'line' and len(coordinates) > 1:
                draw.line(coordinates, fill=color, width=2)
            else:
                for xx, yy in coordinates:
                    if style == 'outlier':
                        draw.ellipse((xx - 4, yy - 4, xx + 4, yy + 4), outline=color, width=2)
                    elif style == 'pulse':
                        draw.polygon([(xx, yy - 5), (xx + 5, yy), (xx, yy + 5), (xx - 5, yy)], fill=color)
                    else:
                        draw.ellipse((xx - 2, yy - 2, xx + 2, yy + 2), fill=color)

    def heatmap(image, box, values):
        x0, y0, x1, y1 = box
        low, high = np.percentile(values, (1, 99))
        if high <= low:
            low, high = values.min(), values.max()
        scaled = np.clip((values - low) / (high - low or 1), 0, 1)
        panel_image = Image.fromarray((scaled * 255).astype('uint8'))
        image.paste(panel_image.resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR), (x0, y0))

    rows = [point.start_row for point in points]
    accepted = [p.velocity if p.status == 'accepted' else np.nan for p in points]
    outliers = [p.velocity if p.status == 'outlier' else np.nan for p in points]
    traces = [(accepted, '#0072bd', 'dot'), (outliers, '#d62728', 'outlier')]
    horizontal = 'Starting scan row'
    if pulse_rows:
        pulses = [p.velocity if p.start_row in pulse_rows else np.nan for p in points]
        traces.append((pulses, '#168353', 'pulse'))
        horizontal += '  •  Green diamonds: pulse peaks'
    mean, _, _, _ = summarize(points)
    mean_label = f'  •  Mean {mean:.4g}' if mean is not None else ''
    image, draw = figure(stem, 455)
    peak_box, trace_box = (75, 78, 565, 390), (680, 78, 1170, 390)
    panel(draw, peak_box, 'Averaged cross-correlation and Gaussian fit', 'Signed shift (pixels)')
    if 'peak' in diagnostics:
        x, profile, fit = diagnostics['peak']
        plot(draw, peak_box, x, [(profile, '#0072bd', 'line'), (fit, '#d95319', 'line')])
    else:
        draw.text((90, 92), 'No successful fit', fill='#262626', font=font)
    panel(draw, trace_box, 'Speed magnitude (pixels/line)' + mean_label, horizontal)
    plot(draw, trace_box, rows, traces, mean)
    image.save(output / f'{stem} Figure 1.png')

    image, draw = figure(stem, 825)
    raw_box, corr_box, speed_box = ((75, y, 1170, y + 175) for y in (78, 323, 568))
    first, last = columns
    for box, heading, values in (
        (raw_box, f'Raw data (columns {first}–{last})', lines[:, first - 1:last].T),
        (corr_box, 'LSPIV cross-correlation (signed shift across vertical axis)', diagnostics['correlation'].T),
    ):
        heatmap(image, box, values)
        panel(draw, box, heading, f'Scan rows 1–{values.shape[1]}')
    panel(draw, speed_box, 'Fitted speed magnitude (pixels/line)' + mean_label, horizontal)
    plot(draw, speed_box, rows, traces, mean)
    image.save(output / f'{stem} Figure 2.png')
