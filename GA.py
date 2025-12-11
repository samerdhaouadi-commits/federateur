
# ============================================================
# FLOW SHOP + GA + DASHBOARD STREAMLIT
# ============================================================

import random
import math
from copy import deepcopy

import matplotlib.pyplot as plt
import streamlit as st

# ============================================================
# 1) DONNÉES DU PROBLÈME
# ============================================================

JOBS = [1, 2, 3, 4, 5]
MACHINES = [1, 2, 3]

# Temps de traitement p_ij
p = {
    1: {1: 6, 2: 4, 3: 5},
    2: {1: 5, 2: 6, 3: 4},
    3: {1: 7, 2: 5, 3: 6},
    4: {1: 4, 2: 7, 3: 5},
    5: {1: 6, 2: 5, 3: 7},
}

# Arrivées r_i
r = {1: 0, 2: 2, 3: 3, 4: 6, 5: 7}

# Due dates
d = {1: 40, 2: 45, 3: 47, 4: 52, 5: 55}

# Priorités (1 = prioritaire)
PR = {1: 1, 2: 0, 3: 1, 4: 0, 5: 0}

# Coûts de production c_prod_ij
c_prod = {
    1: {1: 48, 2: 40, 3: 60},
    2: {1: 40, 2: 60, 3: 48},
    3: {1: 56, 2: 50, 3: 72},
    4: {1: 32, 2: 70, 3: 60},
    5: {1: 48, 2: 50, 3: 84},
}

# Coût stockage
c_stock = {1: 2.0, 2: 1.5, 3: 2.2, 4: 1.8, 5: 2.0}

# Coût retard
w_late = {1: 12, 2: 10, 3: 11, 4: 9, 5: 10}

# Pannes machines : (alpha, beta)
breakdowns = {
    1: [(12, 17), (38, 43)],   # Machine 1
    2: [(15, 20), (42, 47)],   # Machine 2
    3: [(18, 23), (45, 50)],   # Machine 3
}

BIG_M = 1000.0


# ============================================================
# 2) UTILITAIRES
# ============================================================

def overlaps(a_start, a_end, b_start, b_end):
    """Vrai si les intervalles [a_start, a_end] et [b_start, b_end] se chevauchent."""
    return not (a_end <= b_start or a_start >= b_end)


def adjust_for_breakdowns(start_time, duration, machine_j):
    """
    Décale le début si l’intervalle [start_time, start_time+duration]
    intersecte une panne de la machine j.
    """
    t = start_time
    while True:
        shifted = False
        for (alpha, beta) in breakdowns.get(machine_j, []):
            if overlaps(t, t + duration, alpha, beta):
                t = beta
                shifted = True
                break
        if not shifted:
            break
    return t


# ============================================================
# 3) DÉCODAGE D’UNE PERMUTATION + KPIs
# ============================================================

def decode_permutation(perm):
    """
    Décodage flow shop d’une permutation.
    Retourne :
    S, C,
    total_cost,
    total_prod_cost,
    total_stock_cost,
    total_late_cost,
    priority_penalty
    """
    S = {i: {j: 0.0 for j in MACHINES} for i in JOBS}
    C = {i: {j: 0.0 for j in MACHINES} for i in JOBS}

    # Construction du planning flow shop avec pannes
    for idx, i in enumerate(perm):
        for j in MACHINES:
            # base = arrivée ou fin sur machine précédente
            base_start = r[i] if j == 1 else C[i][j - 1]

            # contrainte job précédent sur la même machine
            if idx > 0:
                prev_i = perm[idx - 1]
                base_start = max(base_start, C[prev_i][j])

            start = adjust_for_breakdowns(base_start, p[i][j], j)
            S[i][j] = start
            C[i][j] = start + p[i][j]

    # Coût production (ici somme des coûts c_prod_ij)
    total_prod_cost = sum(c_prod[i][j] for i in JOBS for j in MACHINES)

    # Coût stockage
    total_stock_cost = 0.0
    for i in JOBS:
        I_i = C[i][MACHINES[-1]] - S[i][MACHINES[0]]
        total_stock_cost += c_stock[i] * max(0.0, I_i)

    # Coût retard
    total_late_cost = 0.0
    for i in JOBS:
        T_i = max(0.0, C[i][MACHINES[-1]] - d[i])
        total_late_cost += w_late[i] * T_i

    # Pénalité de priorité
    priority_penalty = 0.0
    PENALTY = 1000.0
    for i in JOBS:
        for k in JOBS:
            if i == k:
                continue
            if PR[i] == 1 and PR[k] == 0:
                # i (prioritaire) devrait finir pas après k sur chaque machine
                for j in MACHINES:
                    if C[i][j] > C[k][j] + 1e-6:
                        priority_penalty += PENALTY

    total_cost = total_prod_cost + total_stock_cost + total_late_cost + priority_penalty

    return S, C, total_cost, total_prod_cost, total_stock_cost, total_late_cost, priority_penalty


def compute_lost_time_per_machine():
    """Temps de panne total par machine."""
    lost = {}
    for j, intervals in breakdowns.items():
        total = 0.0
        for (alpha, beta) in intervals:
            total += beta - alpha
        lost[j] = total
    return lost


def compute_machine_utilization(S, C):
    """
    Taux d’utilisation par machine :
    utilisation_j = temps_traitement / horizon
    horizon_j = max( max(C[i][j]), max(beta_panne_j) )
    """
    util = {}
    for j in MACHINES:
        processing_time = sum(p[i][j] for i in JOBS)
        max_Cj = max(C[i][j] for i in JOBS)
        max_beta = max((beta for (alpha, beta) in breakdowns.get(j, [])), default=0.0)
        horizon = max(max_Cj, max_beta)
        if horizon > 0:
            util[j] = processing_time / horizon
        else:
            util[j] = 0.0
    return util


# ============================================================
# 4) GANTT (matplotlib -> Streamlit)
# ============================================================

def build_gantt_figure(S, C):
    fig, ax = plt.subplots(figsize=(10, 5))

    colors = {i: (random.random(), random.random(), random.random()) for i in JOBS}

    yticks = []
    ylabels = []

    for idx, j in enumerate(MACHINES):
        y = idx
        yticks.append(y)
        ylabels.append(f"Machine {j}")

        # Jobs
        for i in JOBS:
            start = S[i][j]
            end = C[i][j]
            ax.barh(y, end - start, left=start, color=colors[i], edgecolor="black")
            ax.text(
                start + (end - start) / 2,
                y,
                f"J{i}",
                va='center',
                ha='center',
                color='white',
                fontsize=8
            )

        # Pannes
        for (alpha, beta) in breakdowns[j]:
            ax.barh(
                y,
                beta - alpha,
                left=alpha,
                color='red',
                alpha=0.3,
                label="Panne" if idx == 0 else None
            )

    ax.set_yticks(yticks)
    ax.set_yticklabels(ylabels)
    ax.set_xlabel("Temps")
    ax.set_title("Diagramme de Gantt (Flow Shop avec pannes & priorités)")
    ax.grid(axis='x', linestyle='--', alpha=0.5)

    # Légende unique pour "Panne"
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(loc="upper right")

    plt.tight_layout()
    return fig


# ============================================================
# 5) ALGORITHME GÉNÉTIQUE
# ============================================================

def fitness(perm):
    _, _, total_cost, _, _, _, _ = decode_permutation(perm)
    return total_cost


def init_population(n):
    return [random.sample(JOBS, len(JOBS)) for _ in range(n)]


def tournament_selection(pop, k=3):
    candidates = random.sample(pop, k)
    return min(candidates, key=fitness)


def order_crossover(p1, p2):
    size = len(p1)
    a, b = sorted(random.sample(range(size), 2))
    child = [None] * size
    child[a:b+1] = p1[a:b+1]
    pos = (b + 1) % size
    for g in p2:
        if g not in child:
            child[pos] = g
            pos = (pos + 1) % size
    return child


def swap_mutation(perm, rate=0.2):
    perm = perm[:]
    if random.random() < rate:
        i, j = random.sample(range(len(perm)), 2)
        perm[i], perm[j] = perm[j], perm[i]
    return perm


def genetic_algorithm(pop_size=40, generations=200, mutation_rate=0.2, tournament_k=3, progress=False):
    pop = init_population(pop_size)
    best = None
    best_cost = float('inf')

    for g in range(generations):
        new_pop = []

        sorted_pop = sorted(pop, key=fitness)
        new_pop.append(sorted_pop[0])

        while len(new_pop) < pop_size:
            p1 = tournament_selection(pop, k=tournament_k)
            p2 = tournament_selection(pop, k=tournament_k)

            child = order_crossover(p1, p2)
            child = swap_mutation(child, rate=mutation_rate)

            new_pop.append(child)

        pop = new_pop
        current_best = min(pop, key=fitness)
        current_cost = fitness(current_best)

        if current_cost < best_cost:
            best_cost = current_cost
            best = current_best

        if progress and g % 20 == 0:
            st.write(f"Génération {g} | Meilleur coût = {best_cost:.2f} | Perm = {best}")

    return best, best_cost



def compute_produced_quantities(S, C):
    """
    Calcule la quantité produite par chaque machine.
    La quantité produite est simplement le nombre de jobs traités sur chaque machine.
    """
    produced_quantities = {j: 0 for j in MACHINES}
    
    for j in MACHINES:
        for i in JOBS:
            if C[i][j] > S[i][j]:  # Si le job a été traité sur la machine j
                produced_quantities[j] += 1  # On compte le job traité
    return produced_quantities
# ============================================================
# 6) APPLICATION STREAMLIT
# ============================================================

import pandas as pd  # Importation nécessaire pour manipuler les tableaux

def main():
    st.set_page_config("Flow Shop GA Dashboard", layout="wide")
    st.title("🧮 Ordonnancement Flow Shop avec Algorithme Génétique (GA)")

    st.markdown(""" 
    Ce dashboard résout un problème **Flow Shop** avec :
    - Arrivées des jobs,
    - Pannes machines,
    - Priorités,
    - Coûts de production, stockage et retard,  
    en utilisant un **Algorithme Génétique (GA)**.
    """)

    # ---- Sidebar : paramètres GA ----
    st.sidebar.header("⚙️ Paramètres GA")

    pop_size = st.sidebar.slider("Taille de la population", min_value=10, max_value=200, value=40, step=10)
    generations = st.sidebar.slider("Nombre de générations", min_value=50, max_value=1000, value=200, step=50)
    mutation_rate = st.sidebar.slider("Taux de mutation", min_value=0.0, max_value=1.0, value=0.2, step=0.05)
    tournament_k = st.sidebar.slider("Taille du tournoi", min_value=2, max_value=5, value=3, step=1)
    show_progress = st.sidebar.checkbox("Afficher progression GA", value=True)

    run_ga = st.sidebar.button("🚀 Lancer l'optimisation")

    if run_ga:
        random.seed(0)

        st.subheader("🔁 Résolution par Algorithme Génétique")
        best_perm, best_cost = genetic_algorithm(
            pop_size=pop_size,
            generations=generations,
            mutation_rate=mutation_rate,
            tournament_k=tournament_k,
            progress=show_progress,
        )

        st.success(f"Meilleure permutation trouvée : {best_perm} | Coût total = {best_cost:.2f}")

        # Décodage des résultats de la meilleure permutation
        S_best, C_best, total_cost, prod_cost, stock_cost, late_cost, prio_penalty = decode_permutation(best_perm)
        lost_times = compute_lost_time_per_machine()
        util = compute_machine_utilization(S_best, C_best)

        # Calculer la quantité produite par machine
        produced_quantities = compute_produced_quantities(S_best, C_best)

        # Créer un tableau (DataFrame) avec tous les résultats
        results_df = pd.DataFrame({
            "Machine": [f"M{j}" for j in MACHINES],
            "Quantité produite": [produced_quantities[j] for j in MACHINES],
            "Coût production": [prod_cost for _ in MACHINES],
            "Coût stockage": [stock_cost for _ in MACHINES],
            "Coût retard": [late_cost for _ in MACHINES],
            "Pénalité priorité": [prio_penalty for _ in MACHINES],
            "Temps de panne": [lost_times.get(j, 0.0) for j in MACHINES],
            "Taux d'utilisation (%)": [round(util[j] * 100, 1) for j in MACHINES],
        })

        # Affichage du tableau avec tous les résultats avant d'afficher le dashboard
        st.subheader("🔍 Résultats détaillés")
        st.table(results_df)

        # ---- KPIs principaux ----
        st.subheader("📊 Tableau de bord KPI")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Coût production", f"{prod_cost:.2f}")
        col2.metric("Coût stockage", f"{stock_cost:.2f}")
        col3.metric("Coût retard", f"{late_cost:.2f}")
        col4.metric("Pénalité priorité", f"{prio_penalty:.2f}")

        st.metric("💰 Coût total", f"{total_cost:.2f}")

        # ---- Temps de panne & utilisation ----
        c1, c2 = st.columns(2)

        with c1:
            st.markdown("### ⏱ Temps de panne par machine")
            panne_table = {
                "Machine": [f"M{j}" for j in MACHINES],
                "Temps de panne": [lost_times.get(j, 0.0) for j in MACHINES],
            }
            st.table(panne_table)

        with c2:
            st.markdown("### ⚙️ Taux d'utilisation par machine")
            util_table = {
                "Machine": [f"M{j}" for j in MACHINES],
                "Utilisation (%)": [round(util[j] * 100, 1) for j in MACHINES],
            }
            st.table(util_table)

        # ---- Gantt ----
        st.subheader("📅 Diagramme de Gantt")
        fig = build_gantt_figure(S_best, C_best)
        st.pyplot(fig)

    else:
        st.info("➡ Configure les paramètres dans la barre latérale puis clique sur **🚀 Lancer l'optimisation**.")


#streamlit run GA.py