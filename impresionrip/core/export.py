"""Export functionality - PNG, separations, PDF."""

from __future__ import annotations
import numpy as np
from typing import Dict, List, Optional, Tuple
from pathlib import Path
from PIL import Image
import io

from .image_model import ImageModel
from impresionrip.utils.image_utils import array_to_pil, ImageArray
from .output import enforce_binary_alpha


def export_png(image: ImageArray, path: str, 
               dpi: Tuple[int, int] = (300, 300),
               bit_depth: int = 16) -> bool:
    """Export image as PNG with transparency."""
    try:
        if image.ndim == 3 and image.shape[2] > 4:
            # PNG holds RGBA only; extra ink channels (W1/W2...) go to separations
            image = image[:, :, :4]
        image = enforce_binary_alpha(image)  # never write partial transparency
        img = array_to_pil(image)
        if bit_depth == 16:
            # Convert to 16-bit
            img = img.convert("RGBA", palette=Image.Palette.ADAPTIVE)
        img.save(path, format="PNG", dpi=dpi, compress_level=6)
        return True
    except Exception as e:
        print(f"Error exporting PNG: {e}")
        return False


def export_png_bytes(image: ImageArray, 
                     dpi: Tuple[int, int] = (300, 300)) -> bytes:
    """Export image as PNG bytes."""
    img = array_to_pil(enforce_binary_alpha(image))
    buffer = io.BytesIO()
    img.save(buffer, format="PNG", dpi=dpi, compress_level=6)
    return buffer.getvalue()


def export_separations(image: ImageArray, path: str,
                       channel_names: Optional[List[str]] = None,
                       dpi: Tuple[int, int] = (300, 300)) -> bool:
    """Export individual channel separations as TIFF files."""
    try:
        h, w, c = image.shape
        if channel_names is None:
            channel_names = ["C", "M", "Y", "K", "W1", "W2", "V"][:c]
        
        base_path = Path(path).with_suffix("")
        base_dir = base_path.parent
        base_name = base_path.name
        
        for i, name in enumerate(channel_names):
            if i >= c:
                break
            channel = image[:, :, i]
            # Convert to grayscale image
            ch_img = Image.fromarray((np.clip(channel, 0, 1) * 65535).astype(np.uint16), 
                                     mode="I;16")
            out_path = base_dir / f"{base_name}_{name}.tif"
            ch_img.save(out_path, format="TIFF", dpi=dpi, compression="tiff_lzw")
        
        return True
    except Exception as e:
        print(f"Error exporting separations: {e}")
        return False


def export_project_package(model: ImageModel, path: str) -> bool:
    """Export complete project package with image and settings."""
    try:
        from .project import Project
        project = Project.from_model(model)
        project.save(path)
        return True
    except Exception as e:
        print(f"Error exporting project: {e}")
        return False


def create_print_ready_pdf(image: ImageArray, path: str,
                           page_size_mm: Tuple[float, float] = (300, 400),
                           margins_mm: Tuple[float, float, float, float] = (10, 10, 10, 10),
                           bleed_mm: float = 3,
                           registration_marks: bool = True,
                           color_bars: bool = True,
                           dpi: int = 300) -> bool:
    """Create print-ready PDF with marks and bleed."""
    try:
        from reportlab.pdfgen import canvas
        from reportlab.lib.units import mm
        from reportlab.lib.pagesizes import A4
        
        page_w, page_h = page_size_mm[0] * mm, page_size_mm[1] * mm
        margin_l, margin_t, margin_r, margin_b = [m * mm for m in margins_mm]
        bleed = bleed_mm * mm
        
        c = canvas.Canvas(str(path), pagesize=(page_w, page_h))
        
        # Calculate image area
        img_w = page_w - margin_l - margin_r - 2 * bleed
        img_h = page_h - margin_t - margin_b - 2 * bleed
        
        # Draw image (convert to JPEG for PDF)
        img_pil = array_to_pil(image)
        img_buffer = io.BytesIO()
        img_pil.save(img_buffer, format="JPEG", quality=95)
        img_buffer.seek(0)
        
        # Draw image centered with bleed
        x = margin_l + bleed
        y = margin_b + bleed
        c.drawInlineImage(img_buffer, x, y, width=img_w, height=img_h)
        
        # Registration marks
        if registration_marks:
            mark_size = 10 * mm
            mark_weight = 0.5 * mm
            # Corners
            corners = [
                (margin_l, margin_b),  # Bottom-left
                (page_w - margin_r - mark_size, margin_b),  # Bottom-right
                (margin_l, page_h - margin_t - mark_size),  # Top-left
                (page_w - margin_r - mark_size, page_h - margin_t - mark_size),  # Top-right
            ]
            for cx, cy in corners:
                # Crosshair
                c.setStrokeColorRGB(0, 0, 0)
                c.setLineWidth(mark_weight)
                c.line(cx, cy + mark_size/2, cx + mark_size, cy + mark_size/2)
                c.line(cx + mark_size/2, cy, cx + mark_size/2, cy + mark_size)
        
        # Color bars
        if color_bars:
            bar_h = 5 * mm
            bar_y = margin_b + bleed + img_h + 2 * mm
            colors = [(1,0,0), (0,1,0), (0,0,1), (0,0,0), (1,1,0), (0,1,1), (1,0,1), (0.5,0.5,0.5)]
            bar_w = img_w / len(colors)
            for i, color in enumerate(colors):
                c.setFillColorRGB(*color)
                c.rect(x + i * bar_w, bar_y, bar_w, bar_h, fill=1, stroke=0)
        
        c.save()
        return True
    except ImportError:
        print("reportlab not installed - PDF export unavailable")
        return False
    except Exception as e:
        print(f"Error creating PDF: {e}")
        return False


def export_for_printer(model: ImageModel, printer_profile: Dict, 
                       output_dir: str) -> Dict[str, str]:
    """Export all files needed for a specific printer (VF13 Pro, etc.)."""
    from .project import Project
    
    output_files = {}
    base_name = Path(model.metadata.filename).stem
    
    # Main PNG
    png_path = f"{output_dir}/{base_name}_print.png"
    if export_png(model.get_processed_for_export(), png_path, 
                  dpi=(printer_profile.get("dpi_x", 720), printer_profile.get("dpi_y", 1440))):
        output_files["main"] = png_path
    
    # Separations
    sep_dir = f"{output_dir}/separations"
    import os
    os.makedirs(sep_dir, exist_ok=True)
    channels = printer_profile.get("ink_channels", ["C", "M", "Y", "K", "W1", "W2", "V"])
    if export_separations(model.get_processed_for_export(), f"{sep_dir}/{base_name}", 
                          channels):
        output_files["separations"] = sep_dir
    
    # Project file
    project_path = f"{output_dir}/{base_name}.irip"
    if export_project_package(model, project_path):
        output_files["project"] = project_path
    
    return output_files