#pragma once

#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <memory>
#include <tuple>
#include <vector>

namespace nb = nanobind;

namespace bynat_native {

inline double linear_quantile_slice(double* buf, std::size_t n, double q) {
    if (n == 0) {
        return std::numeric_limits<double>::quiet_NaN();
    }
    if (n == 1) {
        return buf[0];
    }
    const double idx = q * static_cast<double>(n - 1);
    const std::size_t lo = static_cast<std::size_t>(std::floor(idx));
    const std::size_t hi = static_cast<std::size_t>(std::ceil(idx));
    std::nth_element(buf, buf + lo, buf + n);
    const double lo_val = buf[lo];
    if (lo == hi) {
        return lo_val;
    }
    const double hi_val = *std::min_element(buf + lo + 1, buf + n);
    return lo_val + (idx - static_cast<double>(lo)) * (hi_val - lo_val);
}

inline std::tuple<double, double, double> quartiles_in_place(double* buf, std::size_t n, bool has_inf = false) {
    if (n == 0) {
        const double nan = std::numeric_limits<double>::quiet_NaN();
        return {nan, nan, nan};
    }
    if (n == 1) {
        return {buf[0], buf[0], buf[0]};
    }

    const double q50_idx = 0.5 * static_cast<double>(n - 1);
    const std::size_t q50_lo = static_cast<std::size_t>(std::floor(q50_idx));
    const std::size_t q50_hi = static_cast<std::size_t>(std::ceil(q50_idx));
    std::nth_element(buf, buf + q50_lo, buf + n);
    double median = buf[q50_lo];
    if (q50_lo != q50_hi || (has_inf && q50_lo + 1 < n)) {
        const double q50_hi_val = *std::min_element(buf + q50_lo + 1, buf + n);
        median = buf[q50_lo] + (q50_idx - static_cast<double>(q50_lo)) * (q50_hi_val - buf[q50_lo]);
    }

    const double q25_idx = 0.25 * static_cast<double>(n - 1);
    const std::size_t q25_lo = static_cast<std::size_t>(std::floor(q25_idx));
    const std::size_t q25_hi = static_cast<std::size_t>(std::ceil(q25_idx));
    std::nth_element(buf, buf + q25_lo, buf + q50_lo + 1);
    double q25 = buf[q25_lo];
    if (q25_lo != q25_hi || (has_inf && q25_lo + 1 < n)) {
        const double q25_hi_val = *std::min_element(buf + q25_lo + 1, buf + n);
        q25 = buf[q25_lo] + (q25_idx - static_cast<double>(q25_lo)) * (q25_hi_val - buf[q25_lo]);
    }

    const double q75_idx = 0.75 * static_cast<double>(n - 1);
    const std::size_t q75_lo = static_cast<std::size_t>(std::floor(q75_idx));
    const std::size_t q75_hi = static_cast<std::size_t>(std::ceil(q75_idx));
    const std::size_t right_start = q50_lo;
    std::nth_element(buf + right_start, buf + q75_lo, buf + n);
    double q75 = buf[q75_lo];
    if (q75_lo != q75_hi || (has_inf && q75_lo + 1 < n)) {
        const double q75_hi_val = *std::min_element(buf + q75_lo + 1, buf + n);
        q75 = buf[q75_lo] + (q75_idx - static_cast<double>(q75_lo)) * (q75_hi_val - buf[q75_lo]);
    }

    return {q25, median, q75};
}

inline std::tuple<
    std::int64_t,
    double,
    double,
    double,
    double,
    bool,
    double,
    double,
    double,
    std::int64_t,
    std::int64_t,
    bool>
numeric_stats_kernel(nb::ndarray<const double, nb::ndim<1>, nb::c_contig> values) {
    const double* data = values.data();
    const std::size_t total = values.shape(0);

    std::size_t n = 0;
    double min_val = std::numeric_limits<double>::infinity();
    double max_val = -std::numeric_limits<double>::infinity();
    double sum = 0.0;
    std::int64_t zeros = 0;
    bool has_inf = false;

    std::unique_ptr<double[]> work(total > 0 ? new double[total] : nullptr);

    {
        nb::gil_scoped_release release;
        for (std::size_t i = 0; i < total; ++i) {
            const double x = data[i];
            if (std::isnan(x)) {
                continue;
            }
            if (x < min_val) {
                min_val = x;
            }
            if (x > max_val) {
                max_val = x;
            }
            if (x == 0.0) {
                ++zeros;
            }
            if (!std::isfinite(x)) {
                has_inf = true;
            }
            sum += x;
            work[n++] = x;
        }

        if (n == 0) {
            const double nan = std::numeric_limits<double>::quiet_NaN();
            return {0, nan, nan, nan, nan, false, nan, nan, nan, 0, 0, false};
        }

        const double mean_val = sum / static_cast<double>(n);
        double std_val = std::numeric_limits<double>::quiet_NaN();
        bool has_std = false;
        if (n > 1) {
            has_std = true;
            if (has_inf) {
                std_val = std::numeric_limits<double>::quiet_NaN();
            } else {
                double ss = 0.0;
                for (std::size_t i = 0; i < n; ++i) {
                    const double diff = work[i] - mean_val;
                    ss += diff * diff;
                }
                std_val = std::sqrt(ss / static_cast<double>(n - 1));
            }
        }

        auto [q25, median, q75] = quartiles_in_place(work.get(), n, has_inf);
        const double iqr = q75 - q25;

        std::int64_t outliers = 0;
        bool has_outliers = false;
        if (n >= 5 && std::isfinite(iqr)) {
            has_outliers = true;
            const double lower = q25 - 1.5 * iqr;
            const double upper = q75 + 1.5 * iqr;
            for (std::size_t i = 0; i < n; ++i) {
                const double x = work[i];
                if (x < lower || x > upper) {
                    ++outliers;
                }
            }
        }

        return {
            static_cast<std::int64_t>(n),
            min_val,
            max_val,
            mean_val,
            std_val,
            has_std,
            q25,
            median,
            q75,
            zeros,
            outliers,
            has_outliers,
        };
    }
}

inline std::pair<
    nb::ndarray<nb::numpy, bool, nb::ndim<1>>,
    nb::ndarray<nb::numpy, bool, nb::ndim<1>>>
grouped_iqr_outliers_kernel(
    nb::ndarray<const std::int64_t, nb::ndim<1>, nb::c_contig> group_ids,
    nb::ndarray<const double, nb::ndim<1>, nb::c_contig> values,
    nb::ndarray<const std::uint8_t, nb::ndim<1>, nb::c_contig> unprocessed,
    std::int64_t num_groups,
    std::int64_t min_samples) {
    const std::size_t row_count = group_ids.shape(0);
    const std::int64_t* g_ptr = group_ids.data();
    const double* v_ptr = values.data();
    const std::uint8_t* u_ptr = unprocessed.data();

    bool* valid_raw = new bool[row_count];
    bool* outliers_raw = new bool[row_count];

    {
        nb::gil_scoped_release release;
        const std::size_t g_count = num_groups > 0 ? static_cast<std::size_t>(num_groups) : 0;
        std::vector<std::size_t> counts(g_count, 0);

        for (std::size_t i = 0; i < row_count; ++i) {
            const std::int64_t g = g_ptr[i];
            if (g >= 0 && static_cast<std::size_t>(g) < g_count && !std::isnan(v_ptr[i])) {
                ++counts[static_cast<std::size_t>(g)];
            }
        }

        std::vector<std::size_t> offsets(g_count + 1, 0);
        for (std::size_t g = 0; g < g_count; ++g) {
            offsets[g + 1] = offsets[g] + counts[g];
        }

        std::vector<double> bucket_vals(offsets[g_count]);
        std::vector<std::size_t> cursor = offsets;
        for (std::size_t i = 0; i < row_count; ++i) {
            const std::int64_t g = g_ptr[i];
            const double v = v_ptr[i];
            if (g >= 0 && static_cast<std::size_t>(g) < g_count && !std::isnan(v)) {
                bucket_vals[cursor[static_cast<std::size_t>(g)]++] = v;
            }
        }

        const double nan = std::numeric_limits<double>::quiet_NaN();
        std::vector<double> lower(g_count, nan);
        std::vector<double> upper(g_count, nan);
        std::vector<std::uint8_t> group_valid(g_count, 0);

        for (std::size_t g = 0; g < g_count; ++g) {
            const std::size_t n = counts[g];
            if (static_cast<std::int64_t>(n) < min_samples) {
                continue;
            }
            group_valid[g] = 1;
            double* slice = bucket_vals.data() + offsets[g];
            const auto [q1, median, q3] = quartiles_in_place(slice, n);
            (void)median;
            const double iqr = q3 - q1;
            lower[g] = q1 - 1.5 * iqr;
            upper[g] = q3 + 1.5 * iqr;
        }

        for (std::size_t i = 0; i < row_count; ++i) {
            const std::int64_t g = g_ptr[i];
            const bool is_valid = g >= 0 && static_cast<std::size_t>(g) < g_count && group_valid[static_cast<std::size_t>(g)] != 0;
            valid_raw[i] = is_valid;
            if (!is_valid || u_ptr[i] == 0) {
                outliers_raw[i] = false;
                continue;
            }
            const double v = v_ptr[i];
            const double lo = lower[static_cast<std::size_t>(g)];
            const double hi = upper[static_cast<std::size_t>(g)];
            outliers_raw[i] = !std::isnan(v) && !std::isnan(lo) && (v < lo || v > hi);
        }
    }

    nb::capsule valid_owner(valid_raw, [](void* p) noexcept { delete[] static_cast<bool*>(p); });
    nb::capsule outliers_owner(outliers_raw, [](void* p) noexcept { delete[] static_cast<bool*>(p); });
    return {
        nb::ndarray<nb::numpy, bool, nb::ndim<1>>(valid_raw, {row_count}, valid_owner),
        nb::ndarray<nb::numpy, bool, nb::ndim<1>>(outliers_raw, {row_count}, outliers_owner),
    };
}

}
