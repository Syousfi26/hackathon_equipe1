"""Interface de démonstration — compatible avec le kit officiel."""
import json
import time
from datetime import datetime
from statistics import median
import copy
import pandas as pd
from evaluation.scoring import score_one, summarize, make_judge
from evaluation.truth import compute_truths
from collections import Counter
from pathlib import Path
import streamlit as st
from src import registry
from src.agent import get_agent
from src.config import DB_PATH, HTTP_CACHE_MODE, LLM_MODEL
from src.mcp_bridge import MCP_STATUS
from team_bot import answer

st.set_page_config(page_title='Gen Claude', page_icon='🛡️', layout='wide')
st.markdown("""<style>
 .stApp {background:#fff;color:#393939;}
.block-container {max-width:1180px;padding-top:2rem;padding-bottom:5rem;}
[data-testid="stSidebar"] {background:#fff7f5;border-right:1px solid #f1dfdb;}
[data-testid="stSidebar"] :is(p,h1,h2,h3,label,span) {color:#393939;}
[data-testid="stMetric"] {background:white;border:1px solid #eee;border-radius:20px;padding:16px;}
[data-testid="stChatMessage"] {background:white;border:1px solid #eee;border-radius:22px;padding:16px;margin-bottom:12px;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:24px;box-shadow:0 5px 18px #39393909;}
[data-testid="stButton"] button {border-radius:999px;background:linear-gradient(100deg,#e60000 65%,#ffad45);color:white;border:0;font-weight:600;transition:transform .15s ease;}
[data-testid="stButton"] button:hover {color:white;transform:translateY(-2px);box-shadow:0 4px 12px #e6000025;}
[data-testid="stButton"] button p {color:white;}
.hero {background:linear-gradient(110deg,#fff 15%,#fce4e3 75%,#ffe8cc);padding:22px 28px;border-radius:28px;margin-bottom:22px;border:1px solid #f7e7e2;}
.hero h1 {color:#393939;font-size:2.2rem;margin:0;padding:0;letter-spacing:-1px;}
.hero p {color:#e60000;margin:12px 0 0;font-size:clamp(2rem,4vw,3rem);font-weight:800;letter-spacing:-0.5px;}
.hero .gen-claude {color:#e60000;}
.hero .eyebrow {font-size:11px;letter-spacing:2px;color:#e60000;font-weight:700;}
[data-testid="stChatInput"] {border-radius:24px;}
button[role="tab"][aria-selected="true"] {color:#e60000;}

.question-heading {font-size:1.35rem;font-weight:700;color:#393939;margin:12px 0 4px;}
[data-testid="stTextArea"] textarea {font-size:1.15rem;min-height:100px;border-radius:16px;background:#fff9f7;color:#393939;}
.dance-panel {display:flex;align-items:center;gap:24px;padding:18px 24px;background:linear-gradient(110deg,#fff5f3,#fff0df);border-radius:24px;}
.dance-panel {justify-content:center;}
.dance-panel svg {width:120px;height:135px;flex-shrink:0;}
[data-testid="stFormSubmitButton"] button {background:linear-gradient(100deg,#e60000 65%,#ffad45);color:white;border:0;border-radius:999px;font-weight:700;}
.dance-body {transform-origin:60px 75px;animation:groove .65s ease-in-out infinite alternate;}
.dance-arm {transform-box:fill-box;transform-origin:top center;animation:arms .65s ease-in-out infinite alternate;}
.dance-leg {transform-box:fill-box;transform-origin:top center;animation:legs .65s ease-in-out infinite alternate;}
@keyframes groove {from {transform:translateY(3px) rotate(-12deg);} to {transform:translateY(-8px) rotate(12deg);}}
@keyframes arms {from {transform:rotate(-25deg);} to {transform:rotate(25deg);}}
@keyframes legs {from {transform:rotate(14deg);} to {transform:rotate(-14deg);}}
@media (prefers-reduced-motion:reduce) {.dance-body,.dance-arm,.dance-leg {animation:none;}}
</style>""", unsafe_allow_html=True)

@st.cache_resource(show_spinner='Initialisation des outils…')
def boot():
    return get_agent()

boot()
st.session_state.setdefault('messages', [])
st.session_state.setdefault('pending', None)
st.session_state.setdefault('test_results', {})
st.session_state.setdefault('campaigns', [])

EXAMPLES = {
    '🛡️ Protection des adhérents': 'Combien de contrats résiliés ont encore un prélèvement automatique actif ?',
    '🔎 Vigilance des partenaires': 'Quel est le SIREN de la MGEN ?',
    '⚖️ Obligations réglementaires': 'Quel est le délai de notification à la CNIL en cas de violation de données personnelles ?',
    '🔗 Sécurité des prestations': 'Quels prestataires de soins présents dans les sinistres sont absents du référentiel FINESS ?'
}

# Ne charger que les questions, jamais les réponses attendues.
CATALOG_PATH = Path(__file__).resolve().parent / "evaluation" / "dev_set.jsonl"
CATEGORY_LABELS = {"interne": "Protection des adhérents", "externe": "Vigilance des partenaires", "reglementaire": "Obligations réglementaires", "mixte": "Sécurité des prestations"}

def load_questions():
    with CATALOG_PATH.open(encoding="utf-8") as f:
        return [{k: row[k] for k in ("id", "category", "question")} for line in f if line.strip() for row in [json.loads(line)]]

try:
    QUESTIONS = load_questions()
except (OSError, ValueError, KeyError):
    QUESTIONS = []


def reset():
    st.session_state.messages = []
    st.session_state.pending = None

with st.sidebar:
    st.title('🛡️ Gen Claude')
    st.caption('La confiance au cœur de notre métier')
    st.button('＋ Nouvelle conversation', on_click=reset, use_container_width=True)
    st.divider()
    st.subheader('Nos missions')
    for domain in EXAMPLES:
        st.write('• ' + domain)
    with st.expander('Configuration technique'):
        st.caption(f'Modèle : {LLM_MODEL}')
        st.caption(f'Base : {DB_PATH.name} · Cache : {HTTP_CACHE_MODE}')
        st.write(f'{len(registry.TOOLS)} outils disponibles')
        for source, n in sorted(Counter(t.source for t in registry.TOOLS.values()).items()):
            st.caption(f'{source.replace("src.tools.", "")} : {n}')
        for server, status in MCP_STATUS.items():
            st.caption(f'MCP {server} : {status}')
        for module, err in registry.LOAD_ERRORS.items():
            st.warning(f'{module} ignoré : {err}')
    st.divider()
    st.caption('Notre engagement : des réponses traçables, sans prétendre remplacer la validation humaine.')


def tokens(result):
    usage = result.get('usage') or {}
    return (usage.get('prompt_tokens') or 0) + (usage.get('completion_tokens') or 0)


def render_details(result):
    sources = result.get('sources') or []
    calls = result.get('tool_calls') or []
    if not sources:
        st.caption('Aucune source retournée : réponse à vérifier.')
    with st.expander(f'Sources et justificatifs ({len(sources)})'):
        for source in sources:
            if isinstance(source, str) and source.startswith(('https://', 'http://')):
                st.markdown(f'<{source}>')
            else:
                st.write(source)
    with st.expander(f'Détails techniques · {len(calls)} appels outils'):
        a,b,c = st.columns(3)
        a.metric('Sources', len(sources))
        b.metric('Latence', f"{result.get('latency_s', 0):.2f} s")
        c.metric('Tokens', tokens(result))
        for i, call in enumerate(calls, 1):
            st.markdown(f'**{i}. `{call.get("name", "outil")}`**')
            st.json(call.get('arguments', {}))
            st.text(str(call.get('output_preview', '')))
        st.caption('Les résultats intermédiaires peuvent être tronqués.')

st.markdown("""<div class="hero"><div class="eyebrow">INTELLIGENCE AU SERVICE DU COLLECTIF</div><h1>Gen Claude</h1><p>IA plus qu&#39;à clauder</p></div>""", unsafe_allow_html=True)

DANCE_HTML = '<div class="dance-panel" role="status">\n                    <svg viewBox="0 0 120 135" aria-hidden="true">\n                      <ellipse cx="60" cy="125" rx="33" ry="5" fill="#e6000015"/>\n                      <g class="dance-body" stroke-linecap="round" stroke-linejoin="round">\n                        <path class="dance-leg" d="M53 86 L39 105 L29 119" stroke="#393939" stroke-width="10" fill="none"/>\n                        <path class="dance-leg" d="M67 86 L80 101 L91 113" stroke="#393939" stroke-width="10" fill="none"/>\n                        <path class="dance-arm" d="M43 49 L24 36 L16 18" stroke="#ff5425" stroke-width="9" fill="none"/>\n                        <path class="dance-arm" d="M77 49 L96 37 L104 20" stroke="#ff5425" stroke-width="9" fill="none"/>\n                        <rect x="40" y="42" width="40" height="48" rx="15" fill="#e60000"/>\n                        <path d="M60 55 L70 60 V69 Q68 76 60 80 Q52 76 50 69 V60Z" fill="white"/>\n                        <path d="M55 67 L59 71 L65 64" stroke="#e60000" stroke-width="2" fill="none"/>\n                        <circle cx="60" cy="25" r="17" fill="#ffc6a5"/>\n                        <path d="M44 22 Q45 2 65 8 Q77 10 77 22 Q60 11 44 22" fill="#393939"/>\n                        <circle cx="54" cy="25" r="1.7" fill="#393939"/><circle cx="66" cy="25" r="1.7" fill="#393939"/>\n                        <path d="M54 32 Q60 38 66 32" stroke="#393939" stroke-width="2" fill="none"/>\n                      </g>\n                      <path d="M12 60 l3 -7 l3 7 l7 3 l-7 3 l-3 7 l-3 -7 l-7 -3Z" fill="#ffad45"/>\n                      <circle cx="105" cy="78" r="4" fill="#f67d9c"/>\n                    </svg>\n                    <div><strong>Un instant, Gen Claude analyse votre demande…</strong><br><span>Votre réponse est en cours de préparation.</span></div></div>'

chat_tab, test_tab, perf_tab = st.tabs(['💬 Assistant conformité', '🧪 Tests & validation', '📊 Statistiques & performance'])
with chat_tab:
    st.markdown('<div class="question-heading">Que souhaitez-vous vérifier aujourd’hui ?</div>', unsafe_allow_html=True)
    with st.form('question_form', clear_on_submit=True):
        typed = st.text_area('Votre question', placeholder='Ex. : Combien de contrats résiliés sont encore prélevés ?', label_visibility='collapsed', height=140)
        submitted = st.form_submit_button('Analyser ma question →', use_container_width=True)
    waiting = st.empty()
    if not st.session_state.messages:
        st.caption('Suggestions de questions')
        cols = st.columns(2)
        for i, (domain, example) in enumerate(EXAMPLES.items()):
            if cols[i % 2].button(domain, key=f'suggest_{i}', use_container_width=True):
                st.session_state.pending = example
    for i, message in enumerate(st.session_state.messages):
        with st.chat_message(message['role']):
            st.markdown(message['content'])
            if message.get('details') is not None:
                render_details(message['details'])
                st.download_button('Exporter la réponse', json.dumps(message['details'], ensure_ascii=False, indent=2, default=str), f'controle_{i}.json', 'application/json', key=f'export_chat_{i}')
    question = (typed.strip() if submitted else '') or st.session_state.pending
    st.session_state.pending = None
    if question:
        history = [{ 'role': m['role'], 'content': m['content']} for m in st.session_state.messages]
        st.session_state.messages.append({'role':'user','content':question})
        with st.chat_message('user'):
            st.markdown(question)
        with st.chat_message('assistant'):
            try:
                try:
                    waiting.markdown(DANCE_HTML, unsafe_allow_html=True)
                    result = answer(question, history=history)
                finally:
                    waiting.empty()
            except Exception:
                st.session_state.messages.pop()
                st.error('Le moteur n’a pas pu traiter la demande. Veuillez réessayer ou vérifier sa configuration.')
            else:
                st.session_state.messages.append({'role':'assistant','content':result['answer'],'details':result})
                st.rerun()
with test_tab:
    st.subheader('Banc de tests')
    st.caption('Jeu de développement officiel · chaque question est exécutée sans historique de conversation.')
    categories = list(dict.fromkeys(q['category'] for q in QUESTIONS))
    def state(qid):
        item = st.session_state.test_results.get(qid)
        if item is None: return 'À tester'
        score = item['score']['score']
        if score is None: return 'Non noté'
        if score == 1: return 'Réussi'
        if score > 0: return 'Partiel'
        return 'À revoir'
    counts = Counter(state(q['id']) for q in QUESTIONS)
    for col, label in zip(st.columns(5), ['Réussi','Partiel','À revoir','Non noté','À tester']):
        col.metric(label, counts[label])
    a,b,c = st.columns(3)
    selected = a.selectbox('Domaine', ['Tous'] + categories, format_func=lambda c: CATEGORY_LABELS.get(c,c))
    status_filter = b.selectbox('Statut', ['Tous','Réussi','Partiel','À revoir','Non noté','À tester'])
    search = c.text_input('Recherche', placeholder='FINESS, RGPD…')
    visible = [q for q in QUESTIONS if (selected == 'Tous' or q['category'] == selected) and (status_filter == 'Tous' or state(q['id']) == status_filter) and search.casefold() in (q['id']+' '+q['question']).casefold()]
    use_judge = st.checkbox('Activer le LLM juge (appels supplémentaires)', value=False)
    campaign_name = st.text_input('Nom de la campagne', value='Version actuelle')
    def run_tests(ids):
        raw = [json.loads(line) for line in CATALOG_PATH.read_text(encoding='utf-8').splitlines() if line.strip()]
        judge = make_judge() if use_judge else None
        progress = st.progress(0)
        status = st.empty()
        batch = {}
        for i, q in enumerate([q for q in raw if q['id'] in ids]):
            status.write(f"Test {i+1}/{len(ids)} · {q['id']}")
            started = time.perf_counter()
            try:
                q = compute_truths([q], DB_PATH)[0]
            except Exception as exc:
                r = {'error': f'Référence indisponible : {exc}'}
                score = {'id': q['id'], 'score': None, 'verdict': r['error']}
                elapsed = 0
            else:
                try:
                    r = answer(q['question'])
                except Exception as exc:
                    r = {'error': str(exc)}
                elapsed = time.perf_counter() - started
                try:
                    score = score_one(q, r, judge)
                except Exception as exc:
                    score = {'id': q['id'], 'score': None, 'verdict': f'Notation impossible : {exc}'}
            item = {'question': q['question'], 'category': q['category'], 'weight': q.get('weight',1), 'response': r, 'score': score, 'elapsed': elapsed, 'expected': q.get('truth', q.get('accept', q.get('reference', 'Abstention attendue' if q.get('type')=='abstain' else None)))}
            batch[q['id']] = item
            st.session_state.test_results[q['id']] = item
            progress.progress((i+1)/len(ids))
        st.session_state.campaigns.append({'name': campaign_name, 'date': datetime.now().isoformat(timespec='seconds'), 'judge': use_judge, 'items': copy.deepcopy(batch)})
        status.success('Campagne terminée.')
        st.rerun()
    ids = [q['id'] for q in visible]
    chosen = st.multiselect('Questions à exécuter', ids, default=ids, key='selection_'+','.join(ids))
    retry = [q['id'] for q in QUESTIONS if state(q['id']) in ('À revoir','Partiel')]
    a,b = st.columns(2)
    if a.button(f'Exécuter la sélection ({len(chosen)})', disabled=not chosen): run_tests(chosen)
    if b.button(f'Relancer les tests à revoir ({len(retry)})', disabled=not retry): run_tests(retry)
    st.dataframe(pd.DataFrame([{'ID':q['id'], 'Question':q['question'], 'Domaine':q['category'], 'Statut':state(q['id']), 'Score':st.session_state.test_results.get(q['id'],{}).get('score',{}).get('score')} for q in visible]), hide_index=True, use_container_width=True)
    if visible:
        detail = st.selectbox('Inspecter un contrôle', ids, format_func=lambda id: id+' · '+next(q['question'] for q in visible if q['id']==id))
        item = st.session_state.test_results.get(detail)
        if st.button('Tester ce contrôle', key='single'): run_tests([detail])
        if item:
            st.write(item['score']['verdict'])
            a,b = st.columns(2)
            a.markdown('**Référence attendue**')
            a.write(item.get('expected'))
            b.markdown('**Réponse courte obtenue**')
            b.write(item['response'].get('value'))
            st.markdown(item['response'].get('answer', item['response'].get('error','')))
            render_details(item['response'])
with perf_tab:
    st.subheader('Performance des tests')
    campaigns = st.session_state.campaigns
    def metrics(campaign):
        rows = list(campaign['items'].values())
        refs = [{'id':x['score']['id'],'category':x['category'],'weight':x['weight']} for x in rows]
        summary = summarize(refs,[x['score'] for x in rows])
        return {'Campagne':campaign['name'], 'Date':campaign['date'], 'Tests':len(rows), 'Notés':summary['n_questions_notees'], 'Justesse':summary['score_global'] if summary['n_questions_notees'] else None, 'Latence médiane (s)':median(x['elapsed'] for x in rows), 'Tokens/question':sum(tokens(x['response']) for x in rows)/len(rows)}
    if campaigns:
        st.markdown('### Historique des campagnes')
        st.dataframe(pd.DataFrame([metrics(c) for c in campaigns]), hide_index=True, use_container_width=True)
        st.download_button('Exporter les campagnes (JSON)', json.dumps(campaigns,ensure_ascii=False,indent=2,default=str), 'campagnes.json','application/json')
        if len(campaigns)>1:
            a,b=st.columns(2)
            baseline=a.selectbox('Campagne de référence',range(len(campaigns)),format_func=lambda i:f"{i+1} · {campaigns[i]['name']}")
            current=b.selectbox('Campagne à comparer',range(len(campaigns)),index=len(campaigns)-1,format_func=lambda i:f"{i+1} · {campaigns[i]['name']}")
            x,y=campaigns[baseline],campaigns[current]
            comparable = set(x['items'])==set(y['items']) and x['judge']==y['judge'] and all((x['items'][k]['score']['score'] is None)==(y['items'][k]['score']['score'] is None) for k in x['items'])
            if comparable:
                st.dataframe(pd.DataFrame([metrics(x),metrics(y)]),hide_index=True,use_container_width=True)
            else:
                st.warning('Campagnes non comparables : questions, notation ou juge différents.')
        st.caption('Historique conservé pendant la session Streamlit. Exportez-le avant de fermer la session.')
    items = list(st.session_state.test_results.values())
    if items:
        refs = [{'id': x['score']['id'], 'category': x['category'], 'weight': x['weight']} for x in items]
        summary = summarize(refs, [x['score'] for x in items])
        a,b,c,d = st.columns(4)
        a.metric('Tests exécutés', f'{len(items)}/{len(QUESTIONS)}')
        b.metric('Score de justesse', f"{summary['score_global']:.1f}/100" if summary['n_questions_notees'] else '—')
        c.metric('Latence moyenne', f"{sum(x['elapsed'] for x in items)/len(items):.2f} s")
        d.metric('Tokens moteur', sum(tokens(x['response']) for x in items))
        st.caption(f"{summary['n_questions_notees']} questions notées. Score sur les tests notés uniquement ; ce n’est pas le score final du jury. Tokens du juge exclus.")
        df = pd.DataFrame([{'ID': x['score']['id'], 'Domaine': x['category'], 'Score': x['score']['score'], 'Verdict': x['score']['verdict'], 'Latence (s)': x['elapsed'], 'Tokens': tokens(x['response'])} for x in items])
        if summary['par_categorie']:
            st.bar_chart(pd.Series(summary['par_categorie'], name='Justesse / 100'))
        st.dataframe(df, hide_index=True, use_container_width=True)
        st.download_button('Exporter les résultats (CSV)', df.to_csv(index=False).encode('utf-8-sig'), 'tests_conformite.csv', 'text/csv')
    else:
        st.info('Lancez un test dans l’onglet Tests & validation.')
    st.divider()
    st.subheader('Activité du chatbot')
    results = [m['details'] for m in st.session_state.messages if m.get('details') is not None]
    a,b,c = st.columns(3)
    a.metric('Réponses', len(results))
    b.metric('Tokens', sum(tokens(r) for r in results))
    c.metric('Latence moyenne', f"{sum(r.get('latency_s',0) for r in results)/len(results):.2f} s" if results else '—')
