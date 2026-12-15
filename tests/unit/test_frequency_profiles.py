import pytest

from vna_acessivel.domain.frequency_profiles import (
    CATEGORY_CONVENTIONAL,
    CATEGORY_EXTENDED,
    CATEGORY_RADCOM,
    HAM_REFERENCES,
    channel_for_frequency,
    fm_channel_category,
    fm_channel_frequency_hz,
    fm_channels,
    fm_profiles,
    ham_profiles,
)


def test_fm_channel_count_and_endpoints():
    channels = fm_channels()
    assert len(channels) == 160
    assert channels[0].number == 141
    assert channels[0].frequency_hz == 76_100_000
    assert channels[-1].number == 300
    assert channels[-1].frequency_hz == 107_900_000


def test_fm_channel_spacing_is_200_khz():
    channels = fm_channels()
    differences = {
        b.frequency_hz - a.frequency_hz for a, b in zip(channels, channels[1:])
    }
    assert differences == {200_000}


def test_radcom_channels():
    for number, frequency in ((198, 87_500_000), (199, 87_700_000), (200, 87_900_000)):
        assert fm_channel_frequency_hz(number) == frequency
        assert fm_channel_category(number) == CATEGORY_RADCOM


def test_channel_categories_at_boundaries():
    assert fm_channel_category(141) == CATEGORY_EXTENDED
    assert fm_channel_category(197) == CATEGORY_EXTENDED
    assert fm_channel_category(198) == CATEGORY_RADCOM
    assert fm_channel_category(200) == CATEGORY_RADCOM
    assert fm_channel_category(201) == CATEGORY_CONVENTIONAL
    assert fm_channel_category(300) == CATEGORY_CONVENTIONAL


def test_invalid_channel_numbers():
    for number in (140, 301, 0):
        with pytest.raises(ValueError):
            fm_channel_frequency_hz(number)
        with pytest.raises(ValueError):
            fm_channel_category(number)


def test_channel_for_frequency():
    assert channel_for_frequency(76_100_000) == 141
    assert channel_for_frequency(107_900_000) == 300
    assert channel_for_frequency(87_500_000) == 198
    assert channel_for_frequency(87_600_000) is None
    assert channel_for_frequency(76_000_000) is None


def test_fm_profiles_cover_bands():
    profiles = {profile.name: profile for profile in fm_profiles()}
    assert profiles["FM completa"].start_hz == 76_000_000
    assert profiles["FM completa"].stop_hz == 108_000_000
    assert profiles["FM estendida"].stop_hz == 87_400_000
    assert profiles["Radiodifusão Comunitária"].start_hz == 87_400_000
    assert profiles["FM convencional"].start_hz == 88_000_000


def test_ham_references_have_12_bands():
    assert len(HAM_REFERENCES) == 12
    frequencies = {reference.frequency_hz for reference in HAM_REFERENCES}
    assert 7_100_000 in frequencies
    assert 146_000_000 in frequencies
    assert 435_000_000 in frequencies


def test_ham_profiles_are_centered_on_references():
    profiles = ham_profiles()
    assert len(profiles) == len(HAM_REFERENCES)
    assert profiles[0].start_hz == HAM_REFERENCES[0].frequency_hz - 500_000
    assert profiles[0].stop_hz == HAM_REFERENCES[0].frequency_hz + 500_000
