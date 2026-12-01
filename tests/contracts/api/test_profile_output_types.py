"""Contract: the accessor keeps BaseData profile output; profiling does not."""

import pandas as pd
import pytest

from bynat.cleaning import BaseData
from bynat.profiling import profile as public_profile

pytestmark = pytest.mark.unit

FRAME = pd.DataFrame({"value": [1, 2, 3]})


def test_accessor_profile_still_returns_basedata_for_output_type_basedata():
    result = FRAME.copy().bynat.profile("value", output_type=BaseData)

    assert isinstance(result, BaseData)
    assert "column" in result.columns


def test_accessor_profile_other_output_types_are_unchanged():
    from bynat.profiling import ProfileReport

    assert isinstance(FRAME.copy().bynat.profile(), ProfileReport)
    assert isinstance(FRAME.copy().bynat.profile(output_type=dict), dict)
    assert isinstance(FRAME.copy().bynat.profile(output_type=pd.DataFrame), pd.DataFrame)


def test_public_profiling_profile_still_rejects_basedata():
    with pytest.raises(TypeError, match="Unsupported output_type"):
        public_profile(FRAME, output_type=BaseData)
