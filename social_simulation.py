"""Ephemeral social-feed helpers for the local MatrAIx app.

The opinion transition is deliberately explicit and reproducible.  A small
local Hugging Face model is used only to turn that state into short posts.
Nothing in this module writes conversations to disk.
"""

from __future__ import annotations

import gc
import hashlib
import importlib.util
import math
import random
import re
import threading
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Sequence

import numpy as np


MODEL_ID = "Qwen/Qwen2.5-0.5B-Instruct"
MODEL_CACHE = Path(__file__).resolve().parent / "models" / "huggingface"

FALLBACK_TOPICS = [
    {"title": "Künstliche Intelligenz im Alltag", "traffic": "Simulation"},
    {"title": "Vier-Tage-Woche", "traffic": "Simulation"},
    {"title": "Regulierung von Kryptowährungen", "traffic": "Simulation"},
    {"title": "Datenschutz in sozialen Netzwerken", "traffic": "Simulation"},
    {"title": "Bezahlbarer Wohnraum", "traffic": "Simulation"},
    {"title": "Klimaanpassung in Städten", "traffic": "Simulation"},
    {"title": "Digitale Bildung", "traffic": "Simulation"},
    {"title": "Open-Source-Software", "traffic": "Simulation"},
    {"title": "Ausbau des öffentlichen Verkehrs", "traffic": "Simulation"},
    {"title": "Bargeld oder digitale Zahlung", "traffic": "Simulation"},
]

SOCIAL_FIELD_IDS = (
    "age_bracket",
    "urbanicity",
    "risk_tolerance",
    "decision_style",
    "political_lean",
    "trust_level",
    "media_diet",
    "topic_technology",
    "topic_personal_finance",
    "topic_investing",
    "topic_cryptocurrency",
    "topic_social_media",
    "att_social_media",
    "att_cryptocurrency",
    "att_new_technology",
    "trait_open_mindedness",
    "bfi2_domain_extraversion",
    "bfi2_domain_agreeableness",
    "need_for_closure",
)

PSEUDONYMS = (
    "Alex", "Ari", "Charlie", "Dani", "Eli", "Jona", "Kai", "Kim",
    "Lou", "Mika", "Noa", "Robin", "Sam", "Sascha", "Toni", "Yuki",
    "Ada", "Nika", "Milan", "Romy", "Ira", "Lian", "Sami", "Tala",
)

BLOCKED_VALUES = {
    "",
    "<missing>",
    "missing",
    "unknown",
    "unfamiliar",
    "none",
    "null",
    "n/a",
}


def _stable_number(value: str) -> int:
    return int(hashlib.sha256(value.encode("utf-8")).hexdigest()[:12], 16)


def _safe_text(value: Any, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def _is_useful_value(value: str) -> bool:
    normalized = re.sub(r"\s*\([^)]*\)\s*$", "", value).strip().lower()
    return normalized not in BLOCKED_VALUES and not normalized.startswith("<missing")


class TrendProvider:
    """Fetch public German Google Trends RSS with an in-memory fallback."""

    url = "https://trends.google.com/trending/rss?geo=DE"

    def fetch(self, limit: int = 10) -> tuple[list[dict[str, str]], bool]:
        try:
            request = urllib.request.Request(
                self.url,
                headers={"User-Agent": "MatrAIx-Social-Lab/0.2"},
            )
            with urllib.request.urlopen(request, timeout=4.0) as response:
                payload = response.read(1_000_000)
            root = ET.fromstring(payload)
            namespace = {"ht": "https://trends.google.com/trending/rss"}
            topics: list[dict[str, str]] = []
            for item in root.findall("./channel/item"):
                title = _safe_text(item.findtext("title"), 120)
                traffic = _safe_text(
                    item.findtext("ht:approx_traffic", namespaces=namespace), 40
                )
                if title:
                    topics.append({"title": title, "traffic": traffic or "aktuell"})
                if len(topics) >= limit:
                    break
            if len(topics) >= 4:
                return topics, True
        except Exception:
            pass
        return [dict(topic) for topic in FALLBACK_TOPICS[:limit]], False


def _trait_value(
    row_position: int,
    field_id: str,
    codes: np.ndarray,
    codebooks: list[list[str]],
    schema_by_id: dict[str, tuple[int, dict[str, Any]]],
) -> tuple[str, str] | None:
    match = schema_by_id.get(field_id)
    if match is None:
        return None
    field_index, column = match
    code = int(codes[row_position, field_index])
    if code < 0 or code >= len(codebooks[field_index]):
        return None
    value = str(codebooks[field_index][code])
    if not _is_useful_value(value):
        return None
    return str(column["label"]), value


def _actor_tone(traits: Sequence[dict[str, str]], seed: int) -> str:
    values = " ".join(item["value"].lower() for item in traits)
    if "skeptical" in values or "verifying" in values:
        return "prüfend und knapp"
    if "very high" in values or "risk-seeking" in values:
        return "direkt und pointiert"
    if "agreeable" in values or "warm" in values:
        return "verbindlich und neugierig"
    return ("sachlich", "locker", "fragend", "trocken-humorvoll")[seed % 4]


def build_social_bootstrap(
    k: int,
    solution: dict[str, Any],
    codes: np.ndarray,
    codebooks: list[list[str]],
    schema_columns: list[dict[str, Any]],
    metadata: Any,
    topics: list[dict[str, str]],
    live_topics: bool,
    actors_per_group: int = 5,
) -> dict[str, Any]:
    """Select five real persona rows per group and assign ephemeral topics."""
    labels = solution["labels"]
    schema_by_id = {
        str(column["id"]): (index, column)
        for index, column in enumerate(schema_columns)
    }
    speakers_by_cluster = {
        int(speaker["cluster"]): speaker for speaker in solution["speakers"]
    }
    sample_to_row = {
        int(sample): int(row)
        for row, sample in enumerate(metadata["sample_index"].tolist())
    }

    topic_order = list(range(len(topics)))
    random.SystemRandom().shuffle(topic_order)
    actors: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []

    for cluster in range(k):
        members = np.flatnonzero(labels == cluster)
        speaker = speakers_by_cluster[cluster]
        speaker_row = sample_to_row[int(speaker["sample_index"])]
        rng = np.random.default_rng(20_260_824 + k * 101 + cluster)
        pool = members[members != speaker_row]
        extra_count = min(max(0, actors_per_group - 1), pool.size)
        extra_rows = (
            rng.choice(pool, size=extra_count, replace=False).astype(int).tolist()
            if extra_count
            else []
        )
        selected_rows = [speaker_row, *extra_rows]
        group_actor_ids: list[str] = []

        for row_position in selected_rows:
            sample_index = int(metadata.iloc[row_position]["sample_index"])
            actor_id = f"p{sample_index}"
            seed = _stable_number(actor_id)
            traits: list[dict[str, str]] = []
            for field_id in SOCIAL_FIELD_IDS:
                trait = _trait_value(
                    row_position, field_id, codes, codebooks, schema_by_id
                )
                if trait:
                    label, value = trait
                    traits.append({"label": label, "value": value})
                if len(traits) >= 6:
                    break

            pseudonym = PSEUDONYMS[seed % len(PSEUDONYMS)]
            opinion = round(((seed % 1601) / 1000.0) - 0.8, 3)
            openness = round(0.25 + ((seed // 17) % 601) / 1000.0, 3)
            influence = round(0.3 + ((seed // 29) % 651) / 1000.0, 3)
            is_speaker = row_position == speaker_row
            actor = {
                "id": actor_id,
                "sample_index": sample_index,
                "cluster": cluster,
                "display_name": f"{pseudonym} · P{sample_index:,}".replace(",", "."),
                "handle": f"@{pseudonym.lower()}_{sample_index}",
                "speaker": is_speaker,
                "source": str(metadata.iloc[row_position]["source"]),
                "traits": traits,
                "tone": _actor_tone(traits, seed),
                "opinion": opinion,
                "openness": openness,
                "influence": influence,
            }
            actors.append(actor)
            group_actor_ids.append(actor_id)

        topic_index = topic_order[cluster % len(topic_order)]
        profile = [
            item
            for item in speaker.get("profile", [])
            if _is_useful_value(str(item.get("value", "")))
        ][:3]
        groups.append(
            {
                "cluster": cluster,
                "size": int(solution["sizes"][cluster]),
                "actor_ids": group_actor_ids,
                "topic_index": topic_index,
                "profile": profile,
            }
        )

    return {
        "k": k,
        "actors_per_group": actors_per_group,
        "actors": actors,
        "groups": groups,
        "topics": [
            {"id": f"t{index}", **topic} for index, topic in enumerate(topics)
        ],
        "topics_live": live_topics,
        "ephemeral": True,
    }


class LocalPostGenerator:
    """Lazy local Qwen generator with a deterministic rule-based fallback."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.model = None
        self.tokenizer = None
        self.torch = None
        self.state = "idle"
        self.message = "Lokales Qwen-Modell wird beim ersten Post geladen"
        self.device_name = "noch nicht geladen"
        self.idle_timer: threading.Timer | None = None

    def status(self) -> dict[str, Any]:
        packages = all(
            importlib.util.find_spec(package) is not None
            for package in ("torch", "transformers")
        )
        return {
            "model": MODEL_ID,
            "packages_installed": packages,
            "state": self.state if packages else "fallback",
            "message": self.message
            if packages
            else "LLM-Pakete fehlen; der Feed nutzt vorerst Textvorlagen",
            "device": self.device_name,
            "cache": str(MODEL_CACHE),
        }

    def _load(self) -> None:
        if self.model is not None:
            return
        if not all(
            importlib.util.find_spec(package) is not None
            for package in ("torch", "transformers")
        ):
            raise RuntimeError("torch/transformers not installed")

        self.state = "loading"
        self.message = "Qwen wird einmalig in webapp/models geladen"
        MODEL_CACHE.mkdir(parents=True, exist_ok=True)
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        use_mps = bool(
            hasattr(torch.backends, "mps") and torch.backends.mps.is_available()
        )
        dtype = torch.float16 if use_mps else torch.float32
        self.tokenizer = AutoTokenizer.from_pretrained(
            MODEL_ID, cache_dir=MODEL_CACHE
        )
        self.model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID,
            cache_dir=MODEL_CACHE,
            dtype=dtype,
            low_cpu_mem_usage=True,
        )
        device = torch.device("mps" if use_mps else "cpu")
        self.model.to(device)
        self.model.eval()
        self.torch = torch
        self.device_name = str(device)
        self.state = "ready"
        self.message = f"Qwen lokal bereit ({self.device_name})"

    def _schedule_unload(self, seconds: float = 120.0) -> None:
        if self.idle_timer is not None:
            self.idle_timer.cancel()
        self.idle_timer = threading.Timer(seconds, self.unload)
        self.idle_timer.daemon = True
        self.idle_timer.start()

    def unload(self) -> dict[str, Any]:
        """Release model memory after a pause; downloaded files stay on disk."""
        with self.lock:
            if self.idle_timer is not None:
                self.idle_timer.cancel()
                self.idle_timer = None
            torch_module = self.torch
            self.model = None
            self.tokenizer = None
            self.torch = None
            self.state = "idle"
            self.device_name = "entladen"
            self.message = "Qwen pausiert; wird bei Bedarf aus webapp/models geladen"
        gc.collect()
        try:
            if (
                torch_module is not None
                and hasattr(torch_module.backends, "mps")
                and torch_module.backends.mps.is_available()
            ):
                torch_module.mps.empty_cache()
        except Exception:
            pass
        return self.status()

    @staticmethod
    def _fallback(actor: dict[str, Any], topic: str, context: list[dict]) -> str:
        opinion = float(actor.get("opinion", 0.0))
        positive = (
            f"Bei {topic} sehe ich eher Chancen – aber welche Folgen übersehen wir?",
            f"{topic}: Ich würde das ausprobieren, solange die Regeln transparent bleiben.",
            f"Warum reden wir bei {topic} so oft über Risiken und so selten über Nutzen?",
        )
        negative = (
            f"Bei {topic} bin ich skeptisch. Wer trägt das Risiko, wenn es schiefgeht?",
            f"{topic} klingt gut, bis man nach Kosten und Nebenwirkungen fragt.",
            f"Unpopuläre Meinung: Bei {topic} ist weniger Tempo vielleicht vernünftiger.",
        )
        neutral = (
            f"Was ist bei {topic} eigentlich belegt – und was nur gerade laut?",
            f"Ich habe bei {topic} noch keine feste Meinung. Welche Quelle überzeugt euch?",
            f"{topic}: Können wir Argumente sammeln, bevor sich alle in Lager teilen?",
        )
        choices = positive if opinion > 0.2 else negative if opinion < -0.2 else neutral
        seed = _stable_number(f"{actor.get('id')}|{topic}|{len(context)}")
        if context:
            target_opinion = context[-1].get("opinion")
            same_side = isinstance(target_opinion, (int, float)) and (
                abs(opinion - float(target_opinion)) < 0.75
            )
            opening = (
                "Da gehe ich grundsätzlich mit."
                if same_side
                else "Den Schluss teile ich so nicht."
            )
            return f"{opening} {choices[seed % len(choices)]}"[:300]
        return choices[seed % len(choices)][:300]

    @staticmethod
    def _prompt(actor: dict[str, Any], topic: str, context: list[dict]) -> str:
        opinion = float(actor.get("opinion", 0.0))
        position = (
            "eher befürwortend" if opinion > 0.2 else
            "eher skeptisch" if opinion < -0.2 else
            "abwägend"
        )
        contract = (
            "Gib ausschließlich den fertigen deutschen Text aus: 1–2 natürliche Sätze, "
            "40–240 Zeichen. Keine Überschrift, kein Name, keine Begrüßung, kein Markdown, "
            "keine Regieanweisung und keine Erklärung deiner Aufgabe. Verwende nicht die "
            "Wörter Simulation, Persona, Beitrag verfassen oder Social-Media-Post."
        )
        if context:
            target = _safe_text(context[-1].get("text"), 260)
            task = (
                "Antworte inhaltlich auf die konkrete Aussage unten. Greife genau einen "
                "Gedanken daraus auf und stimme begründet zu oder widersprich begründet. "
                "Nicht zusammenfassen und nicht den ganzen Text wiederholen.\n"
                f"Aussage: {target}"
            )
        else:
            task = (
                "Formuliere eine konkrete Meinung oder Frage zum Thema. Nenne mindestens "
                "einen nachvollziehbaren Grund statt allgemeiner Floskeln."
            )
        return (
            f"{contract}\n"
            f"Thema: {topic}\n"
            f"Eigene Position: {position}\n"
            f"Sprachstil: {_safe_text(actor.get('tone'), 70)}\n"
            f"Aufgabe: {task}"
        )

    @staticmethod
    def _clean(text: str) -> str:
        text = re.sub(
            r"^(?:[-_*\s]*)(?:Titel|Title|Beitrag|Post|Antwort|Kommentar)\s*:\s*",
            "",
            text.strip(),
            flags=re.I,
        )
        text = re.sub(r"\*\*|___+|---+", "", text)
        text = re.sub(r"\[(?:Laut)?kommentar[^\]]*\]", "", text, flags=re.I)
        text = text.strip().strip('"').strip()
        text = re.sub(r"\s+", " ", text)
        if len(text) > 300:
            text = text[:297].rsplit(" ", 1)[0] + "…"
        return text

    @staticmethod
    def _is_valid(text: str, actor: dict[str, Any]) -> bool:
        lowered = text.lower()
        blocked_fragments = (
            "hier ist",
            "kurzer beitrag",
            "mein beitrag",
            "beitrag verfassen",
            "social-media-post",
            "social media post",
            "simulation",
            "persona",
            "lautkommentar",
            "ladies and gentlemen",
            "i hope",
            "title:",
            "titel:",
            "ohne weitere fakten",
            "ich bin zum erstenmal hier",
        )
        own_name = _safe_text(actor.get("display_name"), 80).split("·", 1)[0].strip().lower()
        german_markers = re.findall(
            r"\b(?:ich|wir|der|die|das|den|dem|ist|sind|nicht|aber|weil|wenn|für|bei|mit)\b",
            lowered,
        )
        return (
            35 <= len(text) <= 300
            and len(german_markers) >= 2
            and not any(fragment in lowered for fragment in blocked_fragments)
            and not (own_name and re.search(rf"\b{re.escape(own_name)}\b", lowered))
            and "**" not in text
            and "[" not in text
            and "]" not in text
        )

    @staticmethod
    def transition(
        opinion: float,
        openness: float,
        target_opinion: float | None,
        seed_text: str,
    ) -> float:
        """Bounded-confidence update with mild reactance for distant opinions."""
        if target_opinion is None:
            return round(max(-1.0, min(1.0, opinion)), 3)
        distance = target_opinion - opinion
        if abs(distance) <= 0.9:
            delta = openness * 0.16 * distance
        else:
            delta = -math.copysign((1.0 - openness) * 0.035, distance)
        noise = ((_stable_number(seed_text) % 101) - 50) / 5000.0
        return round(max(-1.0, min(1.0, opinion + delta + noise)), 3)

    def generate(self, payload: dict[str, Any]) -> dict[str, Any]:
        actor = dict(payload.get("actor") or {})
        topic = _safe_text((payload.get("topic") or {}).get("title"), 120)
        context = [
            {
                "author": _safe_text(item.get("author"), 60),
                "text": _safe_text(item.get("text"), 360),
                "opinion": item.get("opinion"),
            }
            for item in list(payload.get("context") or [])[-5:]
            if isinstance(item, dict)
        ]
        if not topic:
            raise ValueError("Ein Thema fehlt")
        opinion = max(-1.0, min(1.0, float(actor.get("opinion", 0.0))))
        openness = max(0.0, min(1.0, float(actor.get("openness", 0.5))))
        target_opinion = None
        if context and isinstance(context[-1].get("opinion"), (int, float)):
            target_opinion = float(context[-1]["opinion"])
        new_opinion = self.transition(
            opinion,
            openness,
            target_opinion,
            f"{actor.get('id')}|{topic}|{context[-1]['text'] if context else ''}",
        )
        actor["opinion"] = new_opinion

        with self.lock:
            if self.idle_timer is not None:
                self.idle_timer.cancel()
                self.idle_timer = None
            try:
                self._load()
                prompt = self._prompt(actor, topic, context)
                messages = [
                    {
                        "role": "system",
                        "content": (
                            "Schreibe wie ein deutschsprachiger Mensch in einem kurzen "
                            "Online-Gespräch. Deine gesamte Antwort ist der sichtbare Text. "
                            "Erfinde keine Tatsachen und vermeide Angriffe auf Personen."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ]
                rendered = self.tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True
                )
                device = next(self.model.parameters()).device
                inputs = self.tokenizer(rendered, return_tensors="pt").to(device)
                with self.torch.inference_mode():
                    output = self.model.generate(
                        **inputs,
                        max_new_tokens=75,
                        do_sample=True,
                        temperature=0.68,
                        top_p=0.82,
                        repetition_penalty=1.15,
                        pad_token_id=self.tokenizer.eos_token_id,
                    )
                generated = output[0, inputs["input_ids"].shape[1] :]
                text = self._clean(
                    self.tokenizer.decode(generated, skip_special_tokens=True)
                )
                if not self._is_valid(text, actor):
                    text = self._fallback(actor, topic, context)
                    model_name = "Geprüfter Textfallback"
                else:
                    model_name = "Qwen2.5-0.5B lokal"
            except Exception as exc:
                if self.model is None:
                    self.state = "fallback"
                    self.message = (
                        "Textvorlagen aktiv; Qwen konnte nicht geladen werden "
                        f"({type(exc).__name__})"
                    )
                text = self._fallback(actor, topic, context)
                model_name = "Regelbasierter Fallback"

        if self.model is not None:
            self._schedule_unload()

        return {
            "text": text,
            "opinion_before": round(opinion, 3),
            "opinion_after": new_opinion,
            "model": model_name,
        }
