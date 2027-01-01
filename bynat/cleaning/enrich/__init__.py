"""Add information from outside your table: translation, locations, currency, and entities.

These methods call outside services, so results are saved in the cache and
not repeated on the next run. You usually call them as methods on `BaseData` or
`df.bynat`, such as `translate_categorical_column` or `convert_to_usd`.
This module is where you plug in your own service.

A provider is any object with the right method. No subclassing needed:
- `Translator`: has `translate(text, target_lang)`. Default: `GoogleTranslatorProvider`.
- `Geocoder`: has `geocode(query)` that returns `(latitude, longitude)`. Default: `NominatimGeocoder`.
- `RateSource`: has `yearly_rates(currency, start_year, end_year)`. Default: `YFinanceRateSource`.

Pass yours with `provider=` on the method that uses it. The default providers need
an extra, for example `pip install 'bynat[translation]'`.

Quick try:
```python
class UpperTranslator:
    def translate(self, text, target_lang):
        return text.upper()

df.bynat.translate_categorical_column("status", provider=UpperTranslator())
```
"""

from .providers import (
    Geocoder,
    GoogleTranslatorProvider,
    NominatimGeocoder,
    RateSource,
    Translator,
    YFinanceRateSource,
)

__all__ = [
    'Translator',
    'Geocoder',
    'RateSource',
    'GoogleTranslatorProvider',
    'NominatimGeocoder',
    'YFinanceRateSource',
]
