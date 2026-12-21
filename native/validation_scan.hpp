#pragma once

#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <tuple>

namespace nb = nanobind;

namespace bynat_native {

inline std::tuple<bool, bool, nb::ndarray<nb::numpy, std::int64_t, nb::ndim<1>>>
numeric_range_scan_kernel(
    nb::ndarray<const double, nb::ndim<1>, nb::c_contig> values,
    nb::ndarray<const std::uint8_t, nb::ndim<1>, nb::c_contig> missing_mask,
    bool has_min,
    double min_val,
    bool min_inclusive,
    bool has_max,
    double max_val,
    bool max_inclusive) {
    const std::size_t n = values.shape(0);
    const double* v_ptr = values.data();
    const std::uint8_t* m_ptr = missing_mask.data();

    bool has_below = false;
    bool has_above = false;
    std::size_t out_n = 0;
    std::int64_t* buf = n > 0 ? new std::int64_t[n] : nullptr;

    {
        nb::gil_scoped_release release;
        for (std::size_t i = 0; i < n; ++i) {
            if (m_ptr[i] != 0) {
                continue;
            }
            const double v = v_ptr[i];
            if (std::isnan(v)) {
                continue;
            }
            const bool below = has_min && (min_inclusive ? (v < min_val) : (v <= min_val));
            const bool above = has_max && (max_inclusive ? (v > max_val) : (v >= max_val));
            if (below) {
                has_below = true;
            }
            if (above) {
                has_above = true;
            }
            if (below || above) {
                buf[out_n++] = static_cast<std::int64_t>(i);
            }
        }
    }

    std::int64_t* out = nullptr;
    if (out_n == 0) {
        delete[] buf;
        out = nullptr;
    } else if (out_n * 2 < n) {
        out = new std::int64_t[out_n];
        std::copy(buf, buf + out_n, out);
        delete[] buf;
    } else {
        out = buf;
    }

    nb::capsule owner(out, [](void* p) noexcept { delete[] static_cast<std::int64_t*>(p); });
    return {
        has_below,
        has_above,
        nb::ndarray<nb::numpy, std::int64_t, nb::ndim<1>>(out, {out_n}, owner),
    };
}

}
