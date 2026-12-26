import os

import pytest

from app.ai import providers


@pytest.mark.skipif(os.getenv("LIVE_AI") != "1", reason="Explicit synthetic provider test")
def test_live():
    usage = []
    for text in ["Pothole on Market Road", "नल से पानी रिस रहा है", "कचरा साचला आहे"]:
        assert providers.analyze(text, ["ROADS", "WATER", "GARBAGE"], usage).summary
    assert len(providers.embed("Pothole", usage)) == 768
