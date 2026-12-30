import streamlit as st
import sqlite3
import os
from pathlib import Path

st.set_page_config(page_title="Escala de voluntários", page_icon="📋", layout="centered")

DB_PATH = os.getenv("DB_PATH", "escala.db")
ADMIN_PASSWORD = st.secrets.get("ADMIN_PASSWORD", os.getenv("ADMIN_PASSWORD", "troque-esta-senha"))

SHIFTS = ["Domingo de manhã", "Domingo à noite", "Quarta-feira"]
CAPACITY = {"Mulher": 4, "Homem": 6}

def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            gender TEXT NOT NULL CHECK(gender IN ('Mulher','Homem')),
            active INTEGER NOT NULL DEFAULT 1
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS votes (
            participant_id INTEGER PRIMARY KEY,
            shift TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(participant_id) REFERENCES participants(id)
        )
    """)
    conn.commit()
    # Seed placeholders only when participant table is empty.
    count = conn.execute("SELECT COUNT(*) FROM participants").fetchone()[0]
    if count == 0:
        rows = [(f"Mulher {i:02d}", "Mulher") for i in range(1, 13)]
        rows += [(f"Homem {i:02d}", "Homem") for i in range(1, 19)]
        conn.executemany("INSERT INTO participants(name, gender) VALUES (?,?)", rows)
        conn.commit()
    return conn

conn = db()

def counts():
    result = {}
    for shift in SHIFTS:
        result[shift] = {}
        for gender in CAPACITY:
            used = conn.execute("""
                SELECT COUNT(*) FROM votes v
                JOIN participants p ON p.id=v.participant_id
                WHERE v.shift=? AND p.gender=?
            """, (shift, gender)).fetchone()[0]
            result[shift][gender] = used
    return result

def participants(gender=None, active_only=True):
    query = "SELECT id,name,gender,active FROM participants"
    clauses, args = [], []
    if gender:
        clauses.append("gender=?")
        args.append(gender)
    if active_only:
        clauses.append("active=1")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY gender, name"
    return conn.execute(query, args).fetchall()

st.title("📋 Escala de voluntários")
st.caption("Escolha seu nome e reserve um dos períodos disponíveis.")

tab_vote, tab_admin = st.tabs(["Fazer inscrição", "Administração"])

with tab_vote:
    all_people = participants()
    already = {
        row[0]: row[1]
        for row in conn.execute("SELECT participant_id,shift FROM votes").fetchall()
    }
    if not all_people:
        st.warning("Não há voluntários ativos cadastrados. Peça à administração para revisar a lista.")
    else:
        options = {f"{name} ({gender.lower()})": pid for pid, name, gender, active in all_people}
        chosen_label = st.selectbox("Selecione seu nome", ["— Selecione —"] + list(options.keys()))
        if chosen_label != "— Selecione —":
            pid = options[chosen_label]
            if pid in already:
                st.info(f"Este nome já está inscrito em: **{already[pid]}**.")
                st.caption("Se precisar trocar, peça à organização para ajustar no painel administrativo.")
            else:
                current_counts = counts()
                available = []
                for shift in SHIFTS:
                    gender = conn.execute("SELECT gender FROM participants WHERE id=?", (pid,)).fetchone()[0]
                    if current_counts[shift][gender] < CAPACITY[gender]:
                        available.append(shift)
                if not available:
                    st.warning("Não há vagas disponíveis para este perfil nos períodos restantes.")
                else:
                    shift_choice = st.radio("Escolha o período", available)
                    if st.button("Confirmar minha inscrição", type="primary", use_container_width=True):
                        gender = conn.execute("SELECT gender FROM participants WHERE id=?", (pid,)).fetchone()[0]
                        conn.execute("BEGIN IMMEDIATE")
                        used = conn.execute("""
                            SELECT COUNT(*) FROM votes v JOIN participants p ON p.id=v.participant_id
                            WHERE v.shift=? AND p.gender=?
                        """, (shift_choice, gender)).fetchone()[0]
                        existing = conn.execute("SELECT 1 FROM votes WHERE participant_id=?", (pid,)).fetchone()
                        if existing:
                            conn.rollback()
                            st.error("Este nome já possui uma inscrição.")
                        elif used >= CAPACITY[gender]:
                            conn.rollback()
                            st.error("Essa categoria acabou de completar. Atualize a página e escolha outro período.")
                        else:
                            conn.execute("INSERT INTO votes(participant_id,shift) VALUES (?,?)", (pid, shift_choice))
                            conn.commit()
                            st.success(f"Inscrição confirmada: **{shift_choice}**.")
                            st.rerun()

    st.divider()
    st.subheader("Vagas disponíveis")
    current_counts = counts()
    for shift in SHIFTS:
        st.markdown(f"**{shift}**")
        c1, c2 = st.columns(2)
        for col, gender in [(c1, "Mulher"), (c2, "Homem")]:
            used = current_counts[shift][gender]
            total = CAPACITY[gender]
            with col:
                st.metric(f"{gender}s", f"{used}/{total}", f"{total-used} vaga(s)")
                st.progress(used / total)

with tab_admin:
    st.subheader("Painel administrativo")
    password = st.text_input("Senha administrativa", type="password")
    if password == ADMIN_PASSWORD:
        st.success("Acesso administrativo liberado.")
        st.caption("Edite os nomes abaixo. Evite excluir ou trocar o perfil de alguém depois que houver inscrições.")
        for gender in ["Mulher", "Homem"]:
            st.markdown(f"**Cadastro de {gender.lower()}es**" if gender == "Mulher" else "**Cadastro de homens**")
            rows = participants(gender=gender, active_only=False)
            for pid, name, g, active in rows:
                cols = st.columns([4, 1, 1])
                new_name = cols[0].text_input("Nome", value=name, key=f"name_{pid}", label_visibility="collapsed")
                is_active = cols[1].checkbox("Ativo", value=bool(active), key=f"active_{pid}")
                if cols[2].button("Salvar", key=f"save_{pid}"):
                    if new_name.strip():
                        conn.execute("UPDATE participants SET name=?, active=? WHERE id=?", (new_name.strip(), int(is_active), pid))
                        conn.commit()
                        st.success("Cadastro atualizado.")
                        st.rerun()
            st.write("")
        st.divider()
        st.subheader("Inscrições realizadas")
        for shift in SHIFTS:
            st.markdown(f"**{shift}**")
            rows = conn.execute("""
                SELECT p.id,p.name,p.gender FROM votes v
                JOIN participants p ON p.id=v.participant_id
                WHERE v.shift=? ORDER BY p.gender,p.name
            """, (shift,)).fetchall()
            if not rows:
                st.caption("Nenhuma inscrição ainda.")
            else:
                for pid, name, gender in rows:
                    cols = st.columns([4, 1])
                    cols[0].write(f"{name} — {gender.lower()}")
                    if cols[1].button("Remover", key=f"remove_{pid}"):
                        conn.execute("DELETE FROM votes WHERE participant_id=?", (pid,))
                        conn.commit()
                        st.rerun()
        st.divider()
        if st.button("Reabrir inscrições: apagar todas as escolhas", type="secondary"):
            st.session_state["confirm_reset"] = True
        if st.session_state.get("confirm_reset"):
            st.warning("Isso apagará todas as inscrições, mas manterá os nomes cadastrados.")
            a, b = st.columns(2)
            if a.button("Sim, apagar inscrições", type="primary"):
                conn.execute("DELETE FROM votes")
                conn.commit()
                st.session_state["confirm_reset"] = False
                st.success("Inscrições apagadas.")
                st.rerun()
            if b.button("Cancelar"):
                st.session_state["confirm_reset"] = False
                st.rerun()
    elif password:
        st.error("Senha incorreta.")
    else:
        st.caption("Área reservada à organização.")
else:
    pass

st.divider()
st.caption("A inscrição é feita pelo nome selecionado. Como não há validação de identidade, cada pessoa deve escolher apenas o próprio nome.")
