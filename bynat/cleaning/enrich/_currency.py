"""Cached conversion of local-currency amounts to USD."""

import logging
import time
from collections import defaultdict
from typing import Any

import pandas as pd

from bynat.caching import CacheManager

from .._internal import FrameT, import_optional, left_merge_aligned
from ._engine import cached_map
from ._internal import lookback_years
from .providers import RateSource, YFinanceRateSource

__all__ = [
    "convert_to_usd",
]

logger = logging.getLogger(__name__)


def convert_to_usd(
    df: FrameT,
    *target_cols: Any,
    country_col: str,
    year_col: str,
    new_cols: bool = True,
    round_decimals: int | None = None,
    provider: RateSource | None = None,
    cache_manager: CacheManager,
) -> FrameT:
    """Convert salary-like columns to USD using country and year rates. Requires the `currency` extra (`pip install 'bynat[currency]'`).

    Notes:
        Currency codes and exchange rates are cached to reduce repeated
        lookups. For non-USD currencies, the yearly mean rate of the
        requested year is used, falling back to earlier years (down to the
        earliest year in the data) when a year has no data. Uncached years
        are downloaded once per currency across the whole range needed.
        Unknown countries and past years without data are cached as misses;
        network errors are not cached.

        A row whose country is already USD is divided by 1.0 without any
        lookup. A row whose currency is unknown, or whose year has no rate
        anywhere in the lookback range, gets `NaN` rather than its original
        value. Conversion divides the value by the rate, so the rate is the
        amount of local currency per one USD.

        The standalone function never modifies `df`. Missing `country_col` or `year_col`,
        no valid target column, or an empty frame returns an unchanged copy
        (a warning is logged for the first two).

    Args:
        df: The source dataframe. The standalone function never modifies it.
        cache_manager: Optional `CacheManager`; a shared manager is resolved when omitted.
        *target_cols: Numeric columns to convert. Names that do not exist in
            `df` are ignored.
        country_col (str): Column containing the country name used to infer
            the local currency.
        year_col (str): Column containing the reference year for historical
            exchange rates.
        new_cols (bool): If True, create new `<column>_usd` columns.
            Otherwise overwrite the original columns. Defaults to True.
        round_decimals (int | None): Optional number of decimal places to
            round the converted values to. Defaults to None.
        provider (RateSource | None): Exchange-rate provider. Defaults to
            Yahoo Finance through `yfinance`.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new dataframe with converted values; the input is not modified.

    Raises:
        ImportError: If the optional `pycountry` or `Babel` dependency is not
            installed, or if the default provider's optional `yfinance`
            dependency is not installed and no `provider` is given.

    """
    required_cols = [country_col, year_col]
    if not all(col in df.columns for col in required_cols):
        logger.warning("Missing required columns: %s. Skipping conversion.", required_cols)

        return df.copy()

    result = df.copy()

    valid_cols = [col for col in target_cols if col in result.columns]
    if not valid_cols:
        logger.warning("No valid target columns found.")

        return result

    if result.empty:
        return result

    pycountry = import_optional("pycountry", "pycountry", "convert_to_usd")
    babel_numbers = import_optional(
        "babel.numbers", "Babel", "convert_to_usd"
    )
    rate_source = provider if provider is not None else YFinanceRateSource()

    func_name = "convert_to_usd"

    unique_pairs = result[[country_col, year_col]].drop_duplicates().dropna()

    valid_years = pd.to_numeric(result[year_col], errors = 'coerce').dropna()
    if valid_years.empty or unique_pairs.empty:
        return result

    min_year_limit = int(valid_years.min())
    current_year = time.localtime().tm_year

    def find_currency(country_name: str) -> str | None:
        """Resolve the first ISO currency code for a country name.

        Args:
            country_name (str): Country name to search.

        Returns:
            str | None: Currency code, or None when no country matches.
        """
        try:
            country = pycountry.countries.search_fuzzy(country_name)[0]

        except LookupError:
            # pycountry found no matching country; remember the miss.
            return None

        currencies = babel_numbers.get_territory_currencies(country.alpha_2)

        return currencies[0] if currencies else None

    currency_cache = cached_map(
        [str(country).strip() for country in unique_pairs[country_col]],
        find_currency,
        "currency_codes",
        max(len(unique_pairs), 1),
        cache_manager = cache_manager,
        func_name = func_name,
        key = str,
        is_cached = lambda cache, country_name: country_name in cache,
        action = "find the currency of",
        label = "currency codes",
    )

    rates_cache = cache_manager.get_column_cache(func_name, "exchange_rates")

    pair_years: list[tuple[Any, Any, str | None, int | None]] = []
    missing_years: dict[str, set[int]] = defaultdict(set)

    for orig_c, orig_y in zip(unique_pairs[country_col], unique_pairs[year_col]):
        curr_code = currency_cache.get(str(orig_c).strip())
        year = None

        if curr_code and curr_code.upper() != 'USD':
            try:
                year = int(float(orig_y))
            except (TypeError, ValueError):
                year = None

            if year is not None:
                for lookback_year in lookback_years(year, min_year_limit):
                    rate_key = f"{curr_code}_{lookback_year}"

                    if rates_cache.get(rate_key):
                        break

                    if rate_key not in rates_cache:
                        missing_years[curr_code].add(lookback_year)

        pair_years.append((orig_c, orig_y, curr_code, year))

    cache_updated = False

    for curr_code, years in missing_years.items():
        start_year, end_year = min(years), max(years)

        try:
            logger.info("Fetching rates for %s from %s to %s...", curr_code, start_year, end_year)
            yearly_rates = rate_source.yearly_rates(curr_code, start_year, end_year)

        except Exception as e:
            # Network or service errors are transient; do not cache them.
            logger.warning("Failed to fetch rates for %s from %s to %s: %s", curr_code, start_year, end_year, e)
            continue

        for year in range(start_year, end_year + 1):
            rate_key = f"{curr_code}_{year}"

            if rate_key in rates_cache and rates_cache[rate_key]:
                continue

            rate = yearly_rates.get(year)

            if rate:
                rates_cache[rate_key] = float(rate)
                cache_updated = True

            elif year < current_year and rate_key not in rates_cache:
                # Past years will not gain data later, so cache the miss.
                rates_cache[rate_key] = None
                cache_updated = True

    if cache_updated:
        cache_manager.save_function_cache(func_name)

    rates_mapping = {}

    for orig_c, orig_y, curr_code, year in pair_years:
        rate = None

        if curr_code and curr_code.upper() == 'USD':
            rate = 1.0

        elif curr_code and year is not None:
            for lookback_year in lookback_years(year, min_year_limit):
                rate = rates_cache.get(f"{curr_code}_{lookback_year}")

                if rate:
                    break

        rates_mapping[(orig_c, orig_y)] = rate

    rates_df = pd.Series(rates_mapping).reset_index()
    if not rates_df.empty:
        rates_df.columns = [country_col, year_col, '_conversion_rate']

        temp_df = left_merge_aligned(result, rates_df, [country_col, year_col])

        for col in valid_cols:
            col_name = f"{col}_usd" if new_cols else col
            result[col_name] = result[col] / temp_df['_conversion_rate']

            if round_decimals is not None:
                result[col_name] = result[col_name].round(round_decimals)

    return result
