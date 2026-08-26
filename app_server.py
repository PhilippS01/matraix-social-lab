#!/usr/bin/env python3
"""Local server for the MatrAIx 50K persona map."""

from __future__ import annotations

import hashlib
import json
import threading
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
from sklearn.metrics import silhouette_score


APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"

from persona_clustering import (
    build_design_matrix,
    build_feature_report,
    cluster_profiles,
    compute_umap_embedding,
    decode_packed_attributes,
    find_representatives,
    fit_clusters,
    load_population,
)
from social_simulation import (  # noqa: E402
    LocalPostGenerator,
    TrendProvider,
    build_social_bootstrap,
)


HOST = "127.0.0.1"
PORT = 8765
DEFAULT_K = 4
MIN_K = 2
MAX_K = 16
CACHE_DIR = APP_DIR / "cache"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class AnalysisEngine:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.ready = False
        self.error: str | None = None
        self.phase = "waiting"
        self.message = "Analyse wird vorbereitet"
        self.progress = 0.0
        self.matrix = None
        self.codes = None
        self.codebooks = None
        self.schema_columns = None
        self.metadata = None
        self.feature_report = None
        self.field_indexes = None
        self.embedding = None
        self.solutions: dict[int, dict] = {}

    def set_status(self, phase: str, message: str, progress: float) -> None:
        with self.lock:
            self.phase = phase
            self.message = message
            self.progress = max(0.0, min(1.0, progress))

    def status(self) -> dict:
        with self.lock:
            return {
                "ready": self.ready,
                "error": self.error,
                "phase": self.phase,
                "message": self.message,
                "progress": self.progress,
                "people": 50_000,
                "default_k": DEFAULT_K,
            }

    def start(self) -> None:
        thread = threading.Thread(target=self._prepare, name="analysis", daemon=True)
        thread.start()

    def _cache_signature(self) -> str:
        persona_path = DATA_DIR / "personas.parquet"
        schema_path = DATA_DIR / "persona_codes.schema.json"
        digest = hashlib.sha256()
        for path in (persona_path, schema_path):
            digest.update(str(path.stat().st_size).encode())
            digest.update(str(path.stat().st_mtime_ns).encode())
        digest.update(b"behavioral|coverage=.15|entropy=.05|source_nmi=.35|max=160")
        digest.update(b"umap|fit=20000|neighbors=30|min_dist=.08|cosine")
        return digest.hexdigest()

    def _load_cached_embedding(self, signature: str) -> np.ndarray | None:
        metadata_path = CACHE_DIR / "map-cache.json"
        embedding_path = CACHE_DIR / "embedding.npy"
        if not metadata_path.exists() or not embedding_path.exists():
            return None
        try:
            cache_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            if cache_metadata.get("signature") != signature:
                return None
            embedding = np.load(embedding_path)
            if embedding.shape != (50_000, 2):
                return None
            return embedding
        except Exception:
            return None

    def _save_cached_embedding(self, signature: str, embedding: np.ndarray) -> None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        temporary_path = CACHE_DIR / "embedding.tmp.npy"
        np.save(temporary_path, embedding.astype(np.float32))
        temporary_path.replace(CACHE_DIR / "embedding.npy")
        (CACHE_DIR / "map-cache.json").write_text(
            json.dumps({"signature": signature}, indent=2) + "\n",
            encoding="utf-8",
        )

    def _prepare(self) -> None:
        try:
            self.set_status("loading", "50.000 Personas werden geladen", 0.08)
            table, self.schema_columns = load_population(DATA_DIR)

            self.set_status("decoding", "1.290 Merkmale werden dekodiert", 0.22)
            self.codes, self.codebooks, self.metadata = decode_packed_attributes(
                table, self.schema_columns
            )

            self.set_status("features", "Verhaltensmerkmale werden ausgewählt", 0.38)
            self.feature_report = build_feature_report(
                self.codes,
                self.schema_columns,
                self.metadata,
                mode="behavioral",
                min_coverage=0.15,
                min_entropy=0.05,
                max_source_nmi=0.35,
                max_features=160,
            )
            self.matrix, self.field_indexes, _ = build_design_matrix(
                self.codes, self.feature_report
            )

            signature = self._cache_signature()
            self.embedding = self._load_cached_embedding(signature)
            if self.embedding is None:
                self.set_status(
                    "embedding",
                    "UMAP-Karte wird auf allen 50.000 Personen trainiert",
                    0.52,
                )
                self.embedding, _ = compute_umap_embedding(
                    self.matrix,
                    fit_size=20_000,
                    n_neighbors=30,
                    min_dist=0.08,
                )
                self._save_cached_embedding(signature, self.embedding)
            else:
                self.set_status("embedding", "Gespeicherte UMAP-Karte geladen", 0.72)

            self.set_status("clustering", "Vier Startgruppen werden gebildet", 0.82)
            self._fit_solution(DEFAULT_K)
            with self.lock:
                self.ready = True
                self.phase = "ready"
                self.message = "Karte ist bereit"
                self.progress = 1.0
        except Exception as exc:
            with self.lock:
                self.error = f"{type(exc).__name__}: {exc}"
                self.phase = "error"
                self.message = "Die Analyse konnte nicht gestartet werden"
            traceback.print_exc()

    def _fit_solution(self, k: int) -> dict:
        if k in self.solutions:
            return self.solutions[k]
        model, labels = fit_clusters(self.matrix, k)
        representatives = find_representatives(self.matrix, model)
        sizes, representative_rows, profiles = cluster_profiles(
            labels,
            representatives,
            self.codes,
            self.codebooks,
            self.schema_columns,
            self.field_indexes,
            self.metadata,
            top_features=6,
        )
        score = float(
            silhouette_score(
                self.matrix,
                labels,
                metric="cosine",
                sample_size=3_000,
                random_state=20_260_824,
            )
        )
        profile_records = {
            int(record["cluster"]): record for record in profiles.to_dict("records")
        }
        speakers = []
        for record in representative_rows.to_dict("records"):
            cluster = int(record["cluster"])
            profile = profile_records[cluster]
            profile_values = [
                {"label": key, "value": value}
                for key, value in profile.items()
                if key not in {"cluster", "size"}
                and "<MISSING>" not in str(value).upper()
                and not str(value).lower().startswith(("unfamiliar", "unknown"))
            ]
            existing_labels = {item["label"] for item in profile_values}
            if len(profile_values) < 4:
                for item in self._readable_cluster_profile(cluster, labels):
                    if item["label"] not in existing_labels:
                        profile_values.append(item)
                        existing_labels.add(item["label"])
                    if len(profile_values) >= 6:
                        break
            speakers.append(
                {
                    "cluster": cluster,
                    "sample_index": int(record["sample_index"]),
                    "source": str(record["source"]),
                    "known_attributes": int(record["populated_attribute_count"]),
                    "distance": round(float(record["distance_to_centroid"]), 4),
                    "profile": profile_values[:6],
                }
            )

        source_mix = pd.crosstab(
            pd.Series(labels, name="cluster"),
            self.metadata["source"],
            normalize="index",
        )
        source_dominance = {
            int(cluster): {
                "source": str(row.idxmax()),
                "share": round(float(row.max()), 4),
            }
            for cluster, row in source_mix.iterrows()
        }
        solution = {
            "k": k,
            "labels": labels.astype(np.int16),
            "score": score,
            "sizes": sizes["size"].astype(int).tolist(),
            "speakers": speakers,
            "source_dominance": source_dominance,
        }
        self.solutions[k] = solution
        return solution

    def _readable_cluster_profile(self, cluster: int, labels: np.ndarray) -> list[dict]:
        """Find differentiating non-missing modes for the app's group cards."""
        mask = labels == cluster
        group_size = int(mask.sum())
        candidates = []
        blocked = {"", "unknown", "unfamiliar", "none", "null", "n/a"}
        for field_index in self.field_indexes:
            field_index = int(field_index)
            column = self.schema_columns[field_index]
            if column.get("category") == "Interests: Culture":
                continue
            group_values = self.codes[mask, field_index]
            valid = group_values[group_values >= 0]
            if valid.size < group_size * 0.18:
                continue
            unique, counts = np.unique(valid, return_counts=True)
            ranked = sorted(
                zip(unique.tolist(), counts.tolist()),
                key=lambda item: item[1],
                reverse=True,
            )
            chosen = None
            for code, count in ranked:
                if code >= len(self.codebooks[field_index]):
                    continue
                value = str(self.codebooks[field_index][code]).strip()
                if value.lower() in blocked or value.startswith("<"):
                    continue
                chosen = (int(code), int(count), value)
                break
            if chosen is None:
                continue
            code, count, value = chosen
            group_share = count / group_size
            if group_share < 0.14:
                continue
            global_share = float(np.mean(self.codes[:, field_index] == code))
            coverage = valid.size / group_size
            separation = abs(group_share - global_share)
            ranking_score = 0.55 * separation + 0.25 * coverage + 0.20 * group_share
            candidates.append(
                (
                    ranking_score,
                    {
                        "label": str(column["label"]),
                        "value": f"{value} ({group_share:.0%})",
                    },
                )
            )
        return [item for _, item in sorted(candidates, key=lambda row: row[0], reverse=True)]

    def map_payload(self, k: int) -> dict:
        with self.lock:
            if not self.ready and k != DEFAULT_K:
                raise RuntimeError("Die Basiskarte wird noch trainiert")
            self.phase = "clustering"
            self.message = f"{k} Gruppen werden berechnet"
        solution = self._fit_solution(k)
        coordinates = np.round(self.embedding, 4)
        points = np.column_stack((coordinates, solution["labels"])).tolist()
        with self.lock:
            self.phase = "ready"
            self.message = "Karte ist bereit"
        return {
            "k": k,
            "people": int(self.embedding.shape[0]),
            "feature_count": int(len(self.field_indexes)),
            "score": round(solution["score"], 4),
            "sizes": solution["sizes"],
            "speakers": solution["speakers"],
            "source_dominance": solution["source_dominance"],
            "points": points,
        }

    def social_payload(self, k: int) -> dict:
        if not self.ready:
            raise RuntimeError("Die Gruppen werden noch vorbereitet")
        solution = self._fit_solution(k)
        topics, topics_live = TRENDS.fetch(limit=10)
        return build_social_bootstrap(
            k=k,
            solution=solution,
            codes=self.codes,
            codebooks=self.codebooks,
            schema_columns=self.schema_columns,
            metadata=self.metadata,
            topics=topics,
            live_topics=topics_live,
        )


ENGINE = AnalysisEngine()
TRENDS = TrendProvider()
POST_GENERATOR = LocalPostGenerator()


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "MatrAIxLocal/0.1"

    def log_message(self, format: str, *args) -> None:
        print(f"[webapp] {format % args}")

    def send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Ungültige Anfragegröße") from exc
        if length <= 0:
            return {}
        if length > 64_000:
            raise ValueError("Die Anfrage ist zu groß")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Ungültiges JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("JSON muss ein Objekt sein")
        return payload

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            self.send_json(ENGINE.status())
            return
        if parsed.path == "/api/social/model":
            self.send_json(POST_GENERATOR.status())
            return
        if parsed.path == "/api/social/bootstrap":
            if ENGINE.error:
                self.send_json({"error": ENGINE.error}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            if not ENGINE.ready:
                self.send_json(ENGINE.status(), HTTPStatus.SERVICE_UNAVAILABLE)
                return
            try:
                k = int(parse_qs(parsed.query).get("k", [DEFAULT_K])[0])
                if not MIN_K <= k <= MAX_K:
                    raise ValueError(f"k must be between {MIN_K} and {MAX_K}")
                self.send_json(ENGINE.social_payload(k))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                traceback.print_exc()
                self.send_json(
                    {"error": f"{type(exc).__name__}: {exc}"},
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            return
        if parsed.path == "/api/map":
            if ENGINE.error:
                self.send_json({"error": ENGINE.error}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            if not ENGINE.ready:
                self.send_json(ENGINE.status(), HTTPStatus.SERVICE_UNAVAILABLE)
                return
            try:
                k = int(parse_qs(parsed.query).get("k", [DEFAULT_K])[0])
                if not MIN_K <= k <= MAX_K:
                    raise ValueError(f"k must be between {MIN_K} and {MAX_K}")
                self.send_json(ENGINE.map_payload(k))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                traceback.print_exc()
                self.send_json(
                    {"error": f"{type(exc).__name__}: {exc}"},
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            return
        if parsed.path in STATIC_FILES:
            filename, content_type = STATIC_FILES[parsed.path]
            path = APP_DIR / filename
            if not path.exists():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            body = path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/social/unload":
            self.send_json(POST_GENERATOR.unload())
            return
        if parsed.path != "/api/social/generate":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            payload = self.read_json()
            self.send_json(POST_GENERATOR.generate(payload))
        except ValueError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            traceback.print_exc()
            self.send_json(
                {"error": f"{type(exc).__name__}: {exc}"},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )


def main() -> None:
    ENGINE.start()
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    print(f"MatrAIx Social Lab: http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
