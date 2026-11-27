"""Tests for project I/O and serialization."""

import pytest
import numpy as np
import json
import tempfile
import os

from impresionrip.core import ImageModel, Project, create_project_from_image
from impresionrip.core.filters import ColorTransparencyFilter, HalftoneFilter, WhiteInkFilter


def create_test_image(w: int = 100, h: int = 100) -> np.ndarray:
    """Create a test image with gradient."""
    img = np.zeros((h, w, 4), dtype=np.float32)
    for y in range(h):
        for x in range(w):
            img[y, x, 0] = x / w
            img[y, x, 1] = y / h
            img[y, x, 2] = 0.5
            img[y, x, 3] = 1.0
    return img


class TestProject:
    def test_create_from_image(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        assert project.image_name == "test.png"
        assert project.image_data != ""
        assert project.image_metadata.width == 100
        assert project.image_metadata.height == 100
    
    def test_to_dict(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        data = project.to_dict()
        assert data["version"] == 2
        assert data["image_name"] == "test.png"
        assert "metadata" in data
        assert "filters" in data
    
    def test_json_serialization(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        json_str = project.to_json()
        project2 = Project.from_json(json_str)
        assert project2.image_name == project.image_name
        assert project2.image_data == project.image_data
    
    def test_save_load(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        
        with tempfile.NamedTemporaryFile(suffix=".irip", delete=False) as f:
            temp_path = f.name
        
        try:
            assert project.save(temp_path)
            loaded = Project.load(temp_path)
            assert loaded is not None
            assert loaded.image_name == "test.png"
            assert loaded.image_data == project.image_data
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)
    
    def test_apply_to_model(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        
        # Add a filter to project
        ct_filter = ColorTransparencyFilter()
        ct_filter.add_target((1.0, 0.0, 0.0), 0.1)
        project.filters = [ct_filter.serialize()]
        
        model = ImageModel()
        assert project.apply_to_model(model)
        assert model.has_image
        assert len(model.filter_chain.get_all_filters()) == 1
    
    def test_project_with_multiple_filters(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        
        filters = [
            ColorTransparencyFilter(),
            HalftoneFilter(),
            WhiteInkFilter(),
        ]
        project.filters = [f.serialize() for f in filters]
        
        model = ImageModel()
        assert project.apply_to_model(model)
        assert len(model.filter_chain.get_all_filters()) == 3
    
    def test_project_metadata(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        project.metadata.author = "Test User"
        project.metadata.notes = "Test notes"
        
        data = project.to_dict()
        assert data["metadata"]["author"] == "Test User"
        assert data["metadata"]["notes"] == "Test notes"
    
    def test_white_ink_settings_serialization(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        
        project.white_ink.enabled = True
        project.white_ink.w1_mode = "invaginate"
        project.white_ink.w1_choke_mm = 0.2
        project.white_ink.w2_mode = "extend"
        project.white_ink.w2_spread_mm = 0.2
        
        data = project.to_dict()
        assert data["white_ink"]["enabled"] is True
        assert data["white_ink"]["w1_mode"] == "invaginate"
        assert data["white_ink"]["w1_choke_mm"] == 0.2
    
    def test_ink_limits_serialization(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        
        project.ink_limits.per_channel = {"C": 100, "M": 100, "Y": 90, "K": 100}
        project.ink_limits.total_limit = 300
        
        data = project.to_dict()
        assert data["ink_limits"]["total_limit"] == 300
        assert data["ink_limits"]["per_channel"]["C"] == 100
    
    def test_layout_settings_serialization(self):
        img = create_test_image()
        project = create_project_from_image("test.png", img)
        
        project.layout.enabled = True
        project.layout.sheet_width_mm = 300
        project.layout.gutter_mm = 5
        
        data = project.to_dict()
        assert data["layout"]["enabled"] is True
        assert data["layout"]["sheet_width_mm"] == 300


if __name__ == "__main__":
    pytest.main([__file__, "-v"])