#include <nanobind/nanobind.h>
#include <nanobind/stl/pair.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/tuple.h>
#include <nanobind/stl/vector.h>

#include "aho_corasick.hpp"
#include "hierarchical_mode.hpp"
#include "numeric_stats.hpp"
#include "validation_scan.hpp"

namespace nb = nanobind;

NB_MODULE(_native_ext, m) {
    m.doc() = "Native C++20 accelerator kernels for bynat.";

    m.def(
        "numeric_stats",
        &bynat_native::numeric_stats_kernel,
        nb::arg("values"),
        "Compute single-pass numeric statistics and quartiles.");

    m.def(
        "grouped_iqr_outliers",
        &bynat_native::grouped_iqr_outliers_kernel,
        nb::arg("group_ids"),
        nb::arg("values"),
        nb::arg("unprocessed"),
        nb::arg("num_groups"),
        nb::arg("min_samples"),
        "Compute per-group IQR outlier masks.");

    m.def(
        "first_literal_matches",
        &bynat_native::first_literal_matches_kernel,
        nb::arg("texts"),
        nb::arg("keywords"),
        "Find highest-priority whole-word ASCII literal match indices.");

    m.def(
        "remove_literal_keywords",
        &bynat_native::remove_literal_keywords_kernel,
        nb::arg("texts"),
        nb::arg("keyword_groups"),
        "Sequentially remove whole-word ASCII literal keyword groups.");

    m.def(
        "hierarchical_modes",
        &bynat_native::hierarchical_modes_kernel,
        nb::arg("group_codes"),
        nb::arg("val_codes"),
        nb::arg("min_samples"),
        nb::arg("break_by_first"),
        "Compute bottom-up hierarchical mode rollups over integer codes.");

    m.def(
        "numeric_range_scan",
        &bynat_native::numeric_range_scan_kernel,
        nb::arg("values"),
        nb::arg("missing_mask"),
        nb::arg("has_min"),
        nb::arg("min_val"),
        nb::arg("min_inclusive"),
        nb::arg("has_max"),
        nb::arg("max_val"),
        nb::arg("max_inclusive"),
        "Scan contiguous float64 values against range bounds.");
}
