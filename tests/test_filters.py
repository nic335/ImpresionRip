"""Unit tests for filters."""

import pytest
import numpy as np
from impresionrip.core.filters import (ColorTransparencyFilter, HalftoneFilter, WhiteInkFilter,
                          SharpeningFilter, NoiseReductionFilter, InkLimitingFilter,
                          HalftonePattern, ScreeningAlgorithm, HalftoneLayer)
from impresionrip.core.image_model import ImageModel


def create_test_image(w: int = 100, h: int = 100) -> np.ndarray:
    """Create a test image with gradient."""
    img = np.zeros((h, w, 4), dtype=np.float32)
    for y in range(h):
        for x in range(w):
            img[y, x, 0] = x / w  # R gradient
            img[y, x, 1] = y / h  # G gradient
            img[y, x, 2] = 0.5    # B constant
            img[y, x, 3] = 1.0    # A full
    return img


class TestColorTransparencyFilter:
    def test_basic_creation(self):
        filter = ColorTransparencyFilter()
        assert filter.FILTER_TYPE == "color_transparency"
        assert filter.enabled is True
    
    def test_add_target(self):
        filter = ColorTransparencyFilter()
        filter.add_target((1.0, 0.0, 0.0), 0.1, 0.0)
        assert len(filter.get_targets()) == 1
        assert filter.get_targets()[0].color == (1.0, 0.0, 0.0)
    
    def test_remove_target(self):
        filter = ColorTransparencyFilter()
        filter.add_target((1.0, 0.0, 0.0))
        filter.add_target((0.0, 1.0, 0.0))
        assert filter.remove_target(0) is True
        assert len(filter.get_targets()) == 1
    
    def test_process_removes_color(self):
        filter = ColorTransparencyFilter()
        filter.add_target((1.0, 0.0, 0.0), 0.1)
        
        # Create image with red pixels
        img = create_test_image(10, 10)
        img[5, 5] = [1.0, 0.0, 0.0, 1.0]  # Pure red
        
        result = filter.process(img)
        # Red pixel should be transparent
        assert result[5, 5, 3] < 0.5


class TestHalftoneFilter:
    def test_basic_creation(self):
        filter = HalftoneFilter()
        assert filter.FILTER_TYPE == "halftone"
        assert len(filter.get_layers()) >= 1
    
    def test_add_layer(self):
        filter = HalftoneFilter()
        initial = len(filter.get_layers())
        layer = HalftoneLayer(pattern=HalftonePattern.ROUND_DOTS)
        filter.add_layer(layer)
        assert len(filter.get_layers()) == initial + 1
    
    def test_cmyk_preset(self):
        filter = HalftoneFilter()
        # Would test CMYK preset addition
        pass


class TestWhiteInkFilter:
    def test_basic_creation(self):
        filter = WhiteInkFilter()
        assert filter.FILTER_TYPE == "white_ink"
    
    def test_process_creates_white_channel(self):
        filter = WhiteInkFilter(w1_enabled=True, w1_mode="normal")
        img = create_test_image(50, 50)
        result = filter.process(img)
        # Should have extra channels for white
        assert result.shape[2] >= 5  # RGBA + W1


class TestSharpeningFilter:
    def test_basic_creation(self):
        filter = SharpeningFilter()
        assert filter.FILTER_TYPE == "sharpening"
    
    def test_process(self):
        filter = SharpeningFilter(amount=1.0, radius=1.0)
        img = create_test_image(50, 50)
        result = filter.process(img)
        assert result.shape == img.shape


class TestNoiseReductionFilter:
    def test_basic_creation(self):
        filter = NoiseReductionFilter()
        assert filter.FILTER_TYPE == "noise_reduction"


class TestInkLimitingFilter:
    def test_basic_creation(self):
        filter = InkLimitingFilter()
        assert filter.FILTER_TYPE == "ink_limiting"
    
    def test_process_limits_ink(self):
        filter = InkLimitingFilter(limits_json='{"C": 50, "M": 50, "Y": 50, "K": 50}')
        img = create_test_image(20, 20)
        # Make it high ink - use dark color (RGB 0 = max ink in CMYK)
        img[:, :, :3] = 0.0  # Black = max ink
        result = filter.process(img)
        # CMYK values should be limited - black should be reduced
        # With 50% limit on K, and total 300% limit, result should be darker than original
        assert np.all(result[:, :, :3] <= 0.6)  # Approximate check


class TestFilterChain:
    def test_add_remove_filters(self):
        model = ImageModel()
        model.set_original(create_test_image())
        
        ct_filter = ColorTransparencyFilter()
        model.add_filter(ct_filter)
        assert len(model.filter_chain.get_all_filters()) == 1
        
        model.remove_filter(0)
        assert len(model.filter_chain.get_all_filters()) == 0
    
    def test_undo_redo(self):
        model = ImageModel()
        model.set_original(create_test_image())
        
        ct_filter = ColorTransparencyFilter()
        model.add_filter(ct_filter)
        
        assert model.filter_chain.can_undo()
        model.filter_chain.undo()
        assert len(model.filter_chain.get_all_filters()) == 0


class TestImageModel:
    def test_load_image(self):
        model = ImageModel()
        img = create_test_image()
        model.set_original(img)
        assert model.has_image
        assert model.original.shape == img.shape
    
    def test_preview_generation(self):
        model = ImageModel()
        img = create_test_image(2000, 2000)  # Large image
        model.set_original(img)
        
        preview = model.preview_original
        assert preview is not None
        assert preview.shape[0] <= 1024  # Max preview dim
        assert preview.shape[1] <= 1024


class TestProjectSerialization:
    def test_project_roundtrip(self):
        from impresionrip.core.project import Project
        
        model = ImageModel()
        img = create_test_image(100, 100)
        model.set_original(img)
        
        # Add a filter
        ct_filter = ColorTransparencyFilter()
        ct_filter.add_target((1.0, 0.0, 0.0), 0.1)
        model.add_filter(ct_filter)
        
        # Create project
        project = Project.from_model(model, "test.png")
        
        # Serialize and deserialize
        json_str = project.to_json()
        project2 = Project.from_json(json_str)
        
        assert project2.image_name == "test.png"
        assert len(project2.filters) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])