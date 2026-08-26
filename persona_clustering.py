"""Clustering utilities used by the standalone MatrAIx Social Lab."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import umap
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import (
    normalized_mutual_info_score,
    pairwise_distances_argmin_min,
)
from sklearn.preprocessing import OneHotEncoder


DEFAULT_RANDOM_STATE = 20_260_824

BEHAVIORAL_CATEGORIES = {
    "Demographic: Core",
    "Risk & Decision",
    "Values & Motivation",
    "Worldview: Beliefs",
    "Personality: Character",
    "Personality: Big Five",
    "Personality: Relationships",
    "Behavior: Preferences",
    "Interests: Topics",
    "Interests: Culture",
}

CRYPTO_SOCIAL_FIELDS = {
    "age_bracket",
    "gender_identity",
    "urbanicity",
    "highest_education",
    "socioeconomic_band",
    "risk_tolerance",
    "decision_style",
    "political_lean",
    "trust_level",
    "media_diet",
    "topic_politics",
    "topic_technology",
    "topic_personal_finance",
    "topic_investing",
    "topic_cryptocurrency",
    "topic_social_media",
    "att_social_media",
    "att_cryptocurrency",
    "att_risk_taking",
    "att_authority",
    "att_new_technology",
    "lstyle_social_battery",
    "lstyle_primary_social",
    "lstyle_investment_style",
    "cog_confidence_calibration",
    "cog_risk_framing",
    "trait_open_mindedness",
    "trait_social_intelligence",
    "trait_teamwork",
    "trait_leadership",
    "trait_prudence",
    "trait_self_regulation",
    "trait_competitiveness",
    "val_community",
    "val_social_status",
    "pref_big_group_vs_one_on_one",
    "demo_political_engagement",
    "lifex_financial_trajectory",
    "bfi2_domain_extraversion",
    "bfi2_domain_agreeableness",
    "bfi2_domain_conscientiousness",
    "bfi2_domain_negative_emotionality",
    "bfi2_domain_open_mindedness",
    "bfi2_facet_sociability",
    "bfi2_facet_assertiveness",
    "bfi2_facet_trust",
    "schwartz_value_conformity",
    "mft_authority_subversion",
    "need_for_closure",
    "dospert_financial_risk_tolerance",
    "dospert_social_risk_tolerance",
    "interpersonal_agency_dominance",
    "interpersonal_communion_warmth",
}


def load_population(data_dir: Path) -> tuple[Any, list[dict[str, Any]]]:
    """Load the compact bundled sample and official attribute schema."""
    population_path = data_dir / "personas.parquet"
    schema_path = data_dir / "persona_codes.schema.json"
    table = pq.read_table(population_path)
    schema_columns = json.loads(schema_path.read_text(encoding="utf-8"))["columns"]
    if table.num_rows != 50_000:
        raise ValueError(f"Expected 50,000 personas, found {table.num_rows:,}")
    if len(schema_columns) != 1_290:
        raise ValueError(f"Expected 1,290 schema fields, found {len(schema_columns):,}")
    return table, schema_columns


def _normalized_entropy(values: np.ndarray) -> float:
    values = values[values >= 0]
    if values.size == 0:
        return 0.0
    _, counts = np.unique(values, return_counts=True)
    if counts.size <= 1:
        return 0.0
    probabilities = counts / counts.sum()
    entropy = -np.sum(probabilities * np.log(probabilities))
    return float(entropy / math.log(counts.size))


def decode_packed_attributes(
    table: Any,
    schema_columns: list[dict[str, Any]],
) -> tuple[np.ndarray, list[list[str]], pd.DataFrame]:
    """Decode packed nibbles into integer category codes, preserving overrides.

    Missing values receive code -1. Sparse legacy overrides are assigned their
    exact codebook value when possible and otherwise receive a field-local extra
    category. Text such as "null" is treated as missing only when it is not an
    official category for that field.
    """
    attributes = table["attributes"].combine_chunks().to_pylist()
    packed = np.frombuffer(b"".join(attributes), dtype=np.uint8).reshape(
        table.num_rows, 645
    )
    codes = np.empty((table.num_rows, len(schema_columns)), dtype=np.int16)
    codes[:, 0::2] = packed & 0x0F
    codes[:, 1::2] = packed >> 4

    bitmaps = table["null_bitmap"].combine_chunks().to_pylist()
    bitmap_blob = b"".join(
        bitmap if bitmap is not None else bytes(162) for bitmap in bitmaps
    )
    bitmap_matrix = np.frombuffer(bitmap_blob, dtype=np.uint8).reshape(
        table.num_rows, 162
    )
    missing = np.unpackbits(bitmap_matrix, axis=1, bitorder="little")[:, :1290]
    codes[missing.astype(bool)] = -1

    codebooks = [list(column["values"]) for column in schema_columns]
    extra_code_maps: list[dict[str, int]] = [dict() for _ in schema_columns]
    null_tokens = {"", "null", "none", "nan", "n/a", "unknown"}
    overrides = table["attribute_overrides"].combine_chunks().to_pylist()
    for row_index, row_overrides in enumerate(overrides):
        for item in row_overrides or ():
            field_index = int(item["field_index"])
            value = str(item["value"])
            official_values = codebooks[field_index]
            if value in official_values:
                codes[row_index, field_index] = official_values.index(value)
            elif value.strip().lower() in null_tokens:
                codes[row_index, field_index] = -1
            else:
                extras = extra_code_maps[field_index]
                if value not in extras:
                    extras[value] = len(official_values)
                    official_values.append(value)
                codes[row_index, field_index] = extras[value]

    metadata_fields = [
        "sample_index",
        "global_row_index",
        "source",
        "source_class",
        "source_row_index",
        "source_record_id",
        "populated_attribute_count",
        "region",
    ]
    metadata = pd.DataFrame(
        {field: table[field].combine_chunks().to_pylist() for field in metadata_fields}
    )
    return codes, codebooks, metadata


def build_feature_report(
    codes: np.ndarray,
    schema_columns: list[dict[str, Any]],
    metadata: pd.DataFrame,
    mode: str = "behavioral",
    min_coverage: float = 0.15,
    min_entropy: float = 0.05,
    max_source_nmi: float = 0.35,
    max_features: int = 160,
) -> pd.DataFrame:
    """Score and select informative fields while limiting source leakage."""
    if mode not in {"behavioral", "crypto_social", "all"}:
        raise ValueError("mode must be 'behavioral', 'crypto_social', or 'all'")
    source_codes = pd.factorize(metadata["source"], sort=True)[0]
    rows: list[dict[str, Any]] = []

    for field_index, column in enumerate(schema_columns):
        if mode == "behavioral" and column["category"] not in BEHAVIORAL_CATEGORIES:
            continue
        if mode == "crypto_social" and column["id"] not in CRYPTO_SOCIAL_FIELDS:
            continue
        values = codes[:, field_index]
        coverage = float(np.mean(values >= 0))
        entropy = _normalized_entropy(values)
        source_nmi = float(
            normalized_mutual_info_score(source_codes, values, average_method="arithmetic")
        )
        score = coverage * entropy * (1.0 - source_nmi)
        rows.append(
            {
                "field_index": field_index,
                "id": column["id"],
                "label": column["label"],
                "category": column["category"],
                "coverage": coverage,
                "entropy": entropy,
                "source_nmi": source_nmi,
                "score": score,
            }
        )

    report = pd.DataFrame(rows).sort_values("score", ascending=False)
    report["selected"] = (
        (report["coverage"] >= min_coverage)
        & (report["entropy"] >= min_entropy)
        & (report["source_nmi"] <= max_source_nmi)
    )
    selected_indexes = report.index[report["selected"]][:max_features]
    report["selected"] = False
    report.loc[selected_indexes, "selected"] = True
    return report.reset_index(drop=True)


def build_design_matrix(
    codes: np.ndarray,
    feature_report: pd.DataFrame,
) -> tuple[Any, np.ndarray, OneHotEncoder]:
    """One-hot encode selected categorical fields into a sparse matrix."""
    field_indexes = feature_report.loc[feature_report["selected"], "field_index"].to_numpy(
        dtype=int
    )
    if field_indexes.size < 2:
        raise ValueError("Fewer than two fields survived feature selection")
    encoder = OneHotEncoder(
        handle_unknown="ignore",
        sparse_output=True,
        dtype=np.float32,
    )
    matrix = encoder.fit_transform(codes[:, field_indexes])
    return matrix, field_indexes, encoder


def fit_clusters(
    matrix: Any,
    k: int,
    random_state: int = DEFAULT_RANDOM_STATE,
) -> tuple[MiniBatchKMeans, np.ndarray]:
    """Fit a chosen MiniBatch K-Means solution to all personas."""
    model = MiniBatchKMeans(
        n_clusters=int(k),
        batch_size=2_048,
        n_init=20,
        max_iter=500,
        random_state=random_state,
        reassignment_ratio=0.01,
    )
    return model, model.fit_predict(matrix)


def compute_umap_embedding(
    matrix: Any,
    fit_size: int = 20_000,
    n_neighbors: int = 30,
    min_dist: float = 0.08,
    random_state: int = DEFAULT_RANDOM_STATE,
) -> tuple[np.ndarray, Any]:
    """Fit UMAP on a random subset and transform all 50K personas."""
    reducer = umap.UMAP(
        n_components=2,
        n_neighbors=n_neighbors,
        min_dist=min_dist,
        metric="cosine",
        random_state=random_state,
        low_memory=True,
    )
    if fit_size >= matrix.shape[0]:
        embedding = reducer.fit_transform(matrix)
    else:
        rng = np.random.default_rng(random_state)
        fit_indexes = np.sort(rng.choice(matrix.shape[0], size=fit_size, replace=False))
        reducer.fit(matrix[fit_indexes])
        embedding = reducer.transform(matrix)
    return np.asarray(embedding), reducer


def find_representatives(
    matrix: Any,
    model: MiniBatchKMeans,
) -> pd.DataFrame:
    """Return the real persona nearest each cluster centroid."""
    row_positions: list[int] = []
    distances: list[float] = []
    for cluster in range(model.n_clusters):
        member_positions = np.flatnonzero(model.labels_ == cluster)
        if member_positions.size == 0:
            raise RuntimeError(f"Cluster {cluster} has no members")
        local_position, local_distance = pairwise_distances_argmin_min(
            model.cluster_centers_[cluster : cluster + 1],
            matrix[member_positions],
            metric="euclidean",
        )
        row_positions.append(int(member_positions[int(local_position[0])]))
        distances.append(float(local_distance[0]))
    return pd.DataFrame(
        {
            "cluster": np.arange(model.n_clusters, dtype=int),
            "row_position": row_positions,
            "distance_to_centroid": distances,
        }
    )


def _category_label(code: int, codebook: Sequence[str]) -> str:
    if code < 0:
        return "<MISSING>"
    return codebook[code] if code < len(codebook) else f"<CODE {code}>"


def cluster_profiles(
    labels: np.ndarray,
    representatives: pd.DataFrame,
    codes: np.ndarray,
    codebooks: list[list[str]],
    schema_columns: list[dict[str, Any]],
    field_indexes: np.ndarray,
    metadata: pd.DataFrame,
    top_features: int = 12,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Build sizes, representatives, and human-readable modal profiles."""
    feature_scores = []
    for field_index in field_indexes:
        feature_scores.append(
            (
                int(field_index),
                float(normalized_mutual_info_score(labels, codes[:, field_index])),
            )
        )
    discriminating = [
        field_index
        for field_index, _ in sorted(feature_scores, key=lambda item: item[1], reverse=True)[
            :top_features
        ]
    ]

    cluster_sizes = pd.DataFrame(
        {
            "cluster": np.arange(labels.max() + 1),
            "size": np.bincount(labels),
        }
    )
    representative_rows = representatives.merge(
        metadata.reset_index(names="row_position"), on="row_position", how="left"
    )

    profile_rows: list[dict[str, Any]] = []
    for cluster in range(labels.max() + 1):
        mask = labels == cluster
        record: dict[str, Any] = {"cluster": cluster, "size": int(mask.sum())}
        for field_index in discriminating:
            cluster_values = codes[mask, field_index]
            unique, counts = np.unique(cluster_values, return_counts=True)
            mode_position = int(np.argmax(counts))
            mode_code = int(unique[mode_position])
            label = schema_columns[field_index]["label"]
            value = _category_label(mode_code, codebooks[field_index])
            record[label] = f"{value} ({counts[mode_position] / mask.sum():.0%})"
        profile_rows.append(record)
    profiles = pd.DataFrame(profile_rows)
    return cluster_sizes, representative_rows, profiles

