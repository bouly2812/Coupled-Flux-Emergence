"""
Coupled-Flux-Emergence Simulator (incl. Parameter Sweep & Hysteresis Test)
Author: bouly2812
License: See repository LICENSE (Attribution & Non-Commercial)
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List


@dataclass
class SimulationConfig:
    steps: int = 500
    dt: float = 0.1
    phi_0: float = 1.0           # Grundspannung / statische Potenziallandschaft
    num_streams: int = 12        # Anzahl paralleler, zeitversetzter Ströme (N)
    base_coupling: float = 0.18  # Basiskopplung kappa_{i,0}
    beta: float = 0.65           # Rückkopplungs- / Selbsthaltungsfaktor (0 = linear/entkoppelt)
    memory_decay: float = 0.18   # Abklingrate des Pufferkerns M (analog Elko-Entladung)
    damping_lambda: float = 0.35 # Dämpfungsgewicht lambda
    base_damping: float = 0.8    # Grunddämpfung D(t) (Verluste / Grenzen)
    theta_em: float = 3.2        # Kritischer Emergenz-Schwellenwert Theta_em
    alpha: float = 2.4           # Steilheit des Übergangs (Kipppunkt-Schärfe)
    hysteresis_drop_step: int = 320  # Zeitpunkt, ab dem 70% der Ströme abgeschaltet werden
    seed: int = 42


def sigmoid(x: float) -> float:
    """Numerisch stabile logistische Funktion für P_em(t)."""
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def generate_stream_history(
    cfg: SimulationConfig,
    num_streams_override: int | None = None,
    enable_drop: bool = False,
) -> List[List[float]]:
    """
    Erzeugt N parallele Flüsse J_i(t) mit unterschiedlichen Frequenzen,
    Amplituden und zeitversetzten Bursts. Optional mit Lastabwurf ab hysteresis_drop_step.
    """
    n_streams = cfg.num_streams if num_streams_override is None else num_streams_override
    rng = random.Random(cfg.seed + n_streams)
    history: List[List[float]] = []

    for i in range(n_streams):
        freq = 0.35 + 0.12 * i + rng.uniform(-0.05, 0.05)
        phase = rng.uniform(0.0, 2.0 * math.pi)
        amp = 0.6 + rng.uniform(0.0, 0.7)
        series: List[float] = []

        for step in range(cfg.steps):
            t = step * cfg.dt
            wave = 0.5 + 0.5 * math.sin(freq * t + phase)
            burst = 1.4 if rng.random() < 0.08 else 0.0
            j_val = amp * (0.35 * wave + burst)

            # Hysterese-Test: Nach dem Kipppunkt bleiben nur 30% der Kanäle aktiv
            if enable_drop and step >= cfg.hysteresis_drop_step and i >= max(1, int(n_streams * 0.3)):
                j_val = 0.0

            series.append(j_val)

        history.append(series)

    return history


def run_simulation(
    cfg: SimulationConfig,
    beta_override: float | None = None,
    num_streams_override: int | None = None,
    enable_drop: bool = False,
) -> Dict[str, List[float]]:
    """
    Führt die Zeitreihensimulation für Phi_eff(t), buffer_m(t) und P_em(t) durch.
    """
    beta = cfg.beta if beta_override is None else beta_override
    n_streams = cfg.num_streams if num_streams_override is None else num_streams_override
    rng = random.Random(cfg.seed + 101 + n_streams)
    streams = generate_stream_history(cfg, num_streams_override=n_streams, enable_drop=enable_drop)

    taus = [rng.randint(1, 15) for _ in range(n_streams)]
    kappa_base = [cfg.base_coupling * rng.uniform(0.8, 1.2) for _ in range(n_streams)]

    phi_eff_series: List[float] = []
    p_em_series: List[float] = []
    buffer_series: List[float] = []
    buffer_m: float = 0.0

    for step in range(cfg.steps):
        buffer_m = buffer_m * math.exp(-cfg.memory_decay * cfg.dt)

        coupled_flux_sum = 0.0
        for i in range(n_streams):
            delayed_idx = max(0, step - taus[i])
            j_delayed = streams[i][delayed_idx]
            kappa_i = kappa_base[i] * (1.0 + beta * buffer_m)
            coupled_flux_sum += kappa_i * j_delayed

        phi_eff = cfg.phi_0 + coupled_flux_sum
        buffer_m += 0.18 * max(0.0, phi_eff - cfg.phi_0) * cfg.dt

        d_t = max(0.0, cfg.base_damping + 0.15 * math.sin(step * cfg.dt * 0.25))
        drive = abs(phi_eff) - cfg.damping_lambda * d_t - cfg.theta_em
        p_em = sigmoid(cfg.alpha * drive)

        phi_eff_series.append(phi_eff)
        p_em_series.append(p_em)
        buffer_series.append(buffer_m)

    return {
        "phi_eff": phi_eff_series,
        "p_em": p_em_series,
        "buffer_m": buffer_series,
    }


def summarize(name: str, result: Dict[str, List[float]]) -> None:
    p_vals = result["p_em"]
    phi_vals = result["phi_eff"]
    avg_p = sum(p_vals) / len(p_vals)
    max_p = max(p_vals)
    high_regime_share = sum(1 for p in p_vals if p >= 0.5) / len(p_vals) * 100.0
    avg_phi = sum(phi_vals) / len(phi_vals)

    print(f"=== {name} ===")
    print(f"  Phi_eff (Mittelwert) : {avg_phi:.3f}")
    print(f"  P_em    (Mittelwert) : {avg_p:.3f}")
    print(f"  P_em    (Maximum)    : {max_p:.3f}")
    print(f"  Anteil P_em >= 0.50  : {high_regime_share:.1f}% der Zeitschritte")


def run_parameter_sweep(cfg: SimulationConfig) -> None:
    """
    Prüft den Kipppunkt über verschiedene Stromzahlen N und Kopplungsstärken beta.
    """
    stream_counts = [4, 8, 12, 16, 20]
    betas = [0.0, 0.35, 0.65, 1.0]

    print("=== PARAMETER-SWEEP: Anteil P_em >= 0.50 (%) ===")
    header = "N \\ beta | " + " | ".join(f"{b:>6.2f}" for b in betas)
    print(header)
    print("-" * len(header))

    for n in stream_counts:
        row_cells: List[str] = []
        for b in betas:
            res = run_simulation(cfg, beta_override=b, num_streams_override=n, enable_drop=False)
            p_vals = res["p_em"]
            share = sum(1 for p in p_vals if p >= 0.5) / len(p_vals) * 100.0
            row_cells.append(f"{share:>5.1f}%")
        print(f"{n:>7d} | " + " | ".join(row_cells))


def run_hysteresis_check(cfg: SimulationConfig) -> None:
    """
    Vergleicht, wie lange P_em >= 0.50 nach Abschalten von 70% der Kanäle gehalten wird.
    """
    res_linear = run_simulation(cfg, beta_override=0.0, enable_drop=True)
    res_coupled = run_simulation(cfg, beta_override=cfg.beta, enable_drop=True)

    drop = cfg.hysteresis_drop_step
    hold_linear = sum(1 for p in res_linear["p_em"][drop:] if p >= 0.5)
    hold_coupled = sum(1 for p in res_coupled["p_em"][drop:] if p >= 0.5)

    print("=== HYSTERESE / SELBSTHALTUNG NACH LASTABWURF (ab Step 320) ===")
    print(f"  Schritte mit P_em >= 0.50 (beta = 0.0, linear)   : {hold_linear} Schritte")
    print(f"  Schritte mit P_em >= 0.50 (beta = {cfg.beta}, gekoppelt): {hold_coupled} Schritte")


def maybe_plot(
    cfg: SimulationConfig,
    res_linear: Dict[str, List[float]],
    res_coupled: Dict[str, List[float]],
    res_hyst: Dict[str, List[float]],
) -> None:
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("\nHinweis: 'matplotlib' ist nicht installiert; Grafikausgabe übersprungen.")
        return

    x = [step * cfg.dt for step in range(cfg.steps)]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6.5), sharex=True)

    ax1.plot(x, res_linear["phi_eff"], label="Phi_eff (beta = 0.0, linear)")
    ax1.plot(x, res_coupled["phi_eff"], label=f"Phi_eff (beta = {cfg.beta}, gekoppelt)")
    ax1.plot(x, res_hyst["phi_eff"], linestyle=":", label="Phi_eff (Lastabwurf ab t=32.0)")
    ax1.set_ylabel("Phi_eff(t)")
    ax1.set_title("Coupled-Flux-Emergence: Kipppunkt & Selbsthaltung nach Lastabwurf")
    ax1.legend(loc="upper left")
    ax1.grid(True, alpha=0.3)

    ax2.plot(x, res_linear["p_em"], label="P_em (beta = 0.0)")
    ax2.plot(x, res_coupled["p_em"], label=f"P_em (beta = {cfg.beta})")
    ax2.plot(x, res_hyst["p_em"], linestyle=":", label="P_em (Lastabwurf ab t=32.0)")
    ax2.axhline(0.5, linestyle="--", linewidth=1.0, label="Schwelle P_em = 0.5")
    ax2.axvline(cfg.hysteresis_drop_step * cfg.dt, linestyle="-.", linewidth=0.9, label="70% Lastabwurf")
    ax2.set_xlabel("Zeit t")
    ax2.set_ylabel("P_em(t)")
    ax2.set_ylim(-0.05, 1.05)
    ax2.legend(loc="upper left")
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig("coupled_flux_emergence.png", dpi=150)
    print("\nGrafik gespeichert unter: coupled_flux_emergence.png")


def main() -> None:
    cfg = SimulationConfig()
    res_linear = run_simulation(cfg, beta_override=0.0, enable_drop=False)
    res_coupled = run_simulation(cfg, beta_override=cfg.beta, enable_drop=False)
    res_hyst = run_simulation(cfg, beta_override=cfg.beta, enable_drop=True)

    summarize("Entkoppelter / Linearer Betrieb (beta = 0.0)", res_linear)
    print()
    summarize(f"Zustandsabhängige Kopplung (beta = {cfg.beta})", res_coupled)
    print()
    run_parameter_sweep(cfg)
    print()
    run_hysteresis_check(cfg)
    maybe_plot(cfg, res_linear, res_coupled, res_hyst)


if __name__ == "__main__":
    main()