#pragma once

#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <utility>
#include <vector>

namespace nb = nanobind;

namespace bynat_native {

inline std::uint64_t mix64(std::uint64_t x) {
    x += 0x9e3779b97f4a7c15ULL;
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

inline std::uint64_t hash_key(const std::int64_t* key, std::size_t width) {
    std::uint64_t h = 0x517cc1b727220a95ULL;
    for (std::size_t i = 0; i < width; ++i) {
        h ^= mix64(static_cast<std::uint64_t>(key[i]) + (h << 6) + (h >> 2));
    }
    return h;
}

inline bool keys_equal(const std::int64_t* a, const std::int64_t* b, std::size_t width) {
    for (std::size_t i = 0; i < width; ++i) {
        if (a[i] != b[i]) {
            return false;
        }
    }
    return true;
}

struct CountEntry {
    std::size_t key_offset = 0;
    std::int64_t count = 0;
    std::int64_t first_pos = 0;
};

struct FlatCountTable {
    std::size_t key_width = 0;
    std::vector<std::int64_t> keys;
    std::vector<CountEntry> entries;
    std::vector<std::int64_t> slots;

    explicit FlatCountTable(std::size_t width, std::size_t expected)
        : key_width(width) {
        std::size_t cap = 16;
        while (cap < expected * 2 + 1) {
            cap <<= 1;
        }
        slots.assign(cap, -1);
        entries.reserve(expected);
        keys.reserve(expected * width);
    }

    void grow() {
        const std::size_t new_cap = slots.size() << 1;
        slots.assign(new_cap, -1);
        const std::size_t mask = new_cap - 1;
        for (std::size_t i = 0; i < entries.size(); ++i) {
            const std::int64_t* k = keys.data() + entries[i].key_offset;
            std::size_t slot = static_cast<std::size_t>(hash_key(k, key_width)) & mask;
            while (slots[slot] != -1) {
                slot = (slot + 1) & mask;
            }
            slots[slot] = static_cast<std::int64_t>(i);
        }
    }

    void add(const std::int64_t* k, std::int64_t count, std::int64_t first_pos) {
        if ((entries.size() + 1) * 10 >= slots.size() * 7) {
            grow();
        }
        const std::size_t mask = slots.size() - 1;
        std::size_t slot = static_cast<std::size_t>(hash_key(k, key_width)) & mask;
        while (true) {
            const std::int64_t idx = slots[slot];
            if (idx == -1) {
                const std::size_t new_idx = entries.size();
                const std::size_t offset = keys.size();
                keys.insert(keys.end(), k, k + key_width);
                entries.push_back(CountEntry{offset, count, first_pos});
                slots[slot] = static_cast<std::int64_t>(new_idx);
                return;
            }
            auto& existing = entries[static_cast<std::size_t>(idx)];
            if (keys_equal(keys.data() + existing.key_offset, k, key_width)) {
                existing.count += count;
                if (first_pos < existing.first_pos) {
                    existing.first_pos = first_pos;
                }
                return;
            }
            slot = (slot + 1) & mask;
        }
    }
};

struct WinnerEntry {
    std::size_t key_offset = 0;
    std::int64_t total_count = 0;
    std::int64_t best_count = 0;
    std::int64_t best_first_pos = 0;
    std::int64_t best_val = 0;
};

struct FlatWinnerTable {
    std::size_t key_width = 0;
    std::vector<std::int64_t> keys;
    std::vector<WinnerEntry> entries;
    std::vector<std::int64_t> slots;

    explicit FlatWinnerTable(std::size_t width, std::size_t expected)
        : key_width(width) {
        std::size_t cap = 16;
        while (cap < expected * 2 + 1) {
            cap <<= 1;
        }
        slots.assign(cap, -1);
        entries.reserve(expected);
        keys.reserve(expected * width);
    }

    void grow() {
        const std::size_t new_cap = slots.size() << 1;
        slots.assign(new_cap, -1);
        const std::size_t mask = new_cap - 1;
        for (std::size_t i = 0; i < entries.size(); ++i) {
            const std::int64_t* k = keys.data() + entries[i].key_offset;
            std::size_t slot = static_cast<std::size_t>(hash_key(k, key_width)) & mask;
            while (slots[slot] != -1) {
                slot = (slot + 1) & mask;
            }
            slots[slot] = static_cast<std::int64_t>(i);
        }
    }

    void update(
        const std::int64_t* k,
        std::int64_t val,
        std::int64_t count,
        std::int64_t first_pos,
        bool break_by_first) {
        if ((entries.size() + 1) * 10 >= slots.size() * 7) {
            grow();
        }
        const std::size_t mask = slots.size() - 1;
        std::size_t slot = static_cast<std::size_t>(hash_key(k, key_width)) & mask;
        while (true) {
            const std::int64_t idx = slots[slot];
            if (idx == -1) {
                const std::size_t new_idx = entries.size();
                const std::size_t offset = keys.size();
                keys.insert(keys.end(), k, k + key_width);
                entries.push_back(WinnerEntry{offset, count, count, first_pos, val});
                slots[slot] = static_cast<std::int64_t>(new_idx);
                return;
            }
            auto& existing = entries[static_cast<std::size_t>(idx)];
            if (keys_equal(keys.data() + existing.key_offset, k, key_width)) {
                existing.total_count += count;
                bool replace = false;
                if (count > existing.best_count) {
                    replace = true;
                } else if (count == existing.best_count) {
                    if (break_by_first) {
                        replace = first_pos < existing.best_first_pos;
                    } else {
                        replace = val < existing.best_val;
                    }
                }
                if (replace) {
                    existing.best_count = count;
                    existing.best_first_pos = first_pos;
                    existing.best_val = val;
                }
                return;
            }
            slot = (slot + 1) & mask;
        }
    }
};

inline std::vector<std::pair<
    nb::ndarray<nb::numpy, std::int64_t, nb::ndim<2>>,
    nb::ndarray<nb::numpy, std::int64_t, nb::ndim<1>>>>
hierarchical_modes_kernel(
    nb::ndarray<const std::int64_t, nb::ndim<2>, nb::c_contig> group_codes,
    nb::ndarray<const std::int64_t, nb::ndim<1>, nb::c_contig> val_codes,
    std::int64_t min_samples,
    bool break_by_first) {
    const std::size_t n = group_codes.shape(0);
    const std::size_t levels = group_codes.shape(1);

    struct LevelResult {
        std::size_t rows = 0;
        std::size_t width = 0;
        std::int64_t* groups = nullptr;
        std::int64_t* values = nullptr;
    };

    std::vector<LevelResult> raw_results;
    raw_results.reserve(levels);

    {
        nb::gil_scoped_release release;
        if (levels == 0) {
            return {};
        }

        const std::int64_t* g_ptr = group_codes.data();
        const std::int64_t* v_ptr = val_codes.data();

        FlatCountTable current_table(levels + 1, n > 0 ? std::min<std::size_t>(n, 16384) : 16);
        std::vector<std::int64_t> key_buf(levels + 1);
        for (std::size_t i = 0; i < n; ++i) {
            const std::int64_t* row = g_ptr + i * levels;
            for (std::size_t c = 0; c < levels; ++c) {
                key_buf[c] = row[c];
            }
            key_buf[levels] = v_ptr[i];
            current_table.add(key_buf.data(), 1, static_cast<std::int64_t>(i));
        }

        for (std::size_t k = levels; k >= 1; --k) {
            if (k < levels) {
                FlatCountTable next_table(k + 1, std::max<std::size_t>(16, current_table.entries.size() / 2));
                const std::size_t old_val_idx = k + 1;
                for (const auto& entry : current_table.entries) {
                    const std::int64_t* old_k = current_table.keys.data() + entry.key_offset;
                    for (std::size_t c = 0; c < k; ++c) {
                        key_buf[c] = old_k[c];
                    }
                    key_buf[k] = old_k[old_val_idx];
                    next_table.add(key_buf.data(), entry.count, entry.first_pos);
                }
                current_table = std::move(next_table);
            }

            FlatWinnerTable winners(k, std::max<std::size_t>(16, current_table.entries.size() / 2));
            for (const auto& entry : current_table.entries) {
                const std::int64_t* k_ptr = current_table.keys.data() + entry.key_offset;
                winners.update(k_ptr, k_ptr[k], entry.count, entry.first_pos, break_by_first);
            }

            std::vector<std::size_t> order;
            order.reserve(winners.entries.size());
            for (std::size_t i = 0; i < winners.entries.size(); ++i) {
                if (winners.entries[i].total_count >= min_samples) {
                    order.push_back(i);
                }
            }

            std::sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) {
                const std::int64_t* ka = winners.keys.data() + winners.entries[a].key_offset;
                const std::int64_t* kb = winners.keys.data() + winners.entries[b].key_offset;
                for (std::size_t c = 0; c < k; ++c) {
                    const std::int64_t va = ka[c] == -1 ? std::numeric_limits<std::int64_t>::max() : ka[c];
                    const std::int64_t vb = kb[c] == -1 ? std::numeric_limits<std::int64_t>::max() : kb[c];
                    if (va != vb) {
                        return va < vb;
                    }
                }
                return false;
            });

            const std::size_t rows = order.size();
            std::int64_t* out_groups = new std::int64_t[rows * k];
            std::int64_t* out_values = new std::int64_t[rows];
            for (std::size_t r = 0; r < rows; ++r) {
                const auto& w = winners.entries[order[r]];
                const std::int64_t* wk = winners.keys.data() + w.key_offset;
                for (std::size_t c = 0; c < k; ++c) {
                    out_groups[r * k + c] = wk[c];
                }
                out_values[r] = w.best_val;
            }
            raw_results.push_back(LevelResult{rows, k, out_groups, out_values});
        }
    }

    std::vector<std::pair<
        nb::ndarray<nb::numpy, std::int64_t, nb::ndim<2>>,
        nb::ndarray<nb::numpy, std::int64_t, nb::ndim<1>>>>
        out;
    out.reserve(raw_results.size());
    for (auto& res : raw_results) {
        nb::capsule g_owner(res.groups, [](void* p) noexcept { delete[] static_cast<std::int64_t*>(p); });
        nb::capsule v_owner(res.values, [](void* p) noexcept { delete[] static_cast<std::int64_t*>(p); });
        out.emplace_back(
            nb::ndarray<nb::numpy, std::int64_t, nb::ndim<2>>(res.groups, {res.rows, res.width}, g_owner),
            nb::ndarray<nb::numpy, std::int64_t, nb::ndim<1>>(res.values, {res.rows}, v_owner));
    }
    return out;
}

}
