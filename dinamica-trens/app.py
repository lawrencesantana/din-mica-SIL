import time
import uuid
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates

app = FastAPI()
templates = Jinja2Templates(directory="templates")

# --- CONFIGURAÇÕES DA DINÂMICA (DIFICULDADE: TENSO) ---
INITIAL_DISTANCE = 20   # Começam bem próximos (escala de 0 a 100)
MAX_GAIN = 12           # Máximo que afasta (100% de acerto)
MAX_PENALTY = 24        # Máximo que aproxima (0% de acerto) -> erro pesa 2x

# As 9 perguntas da dinâmica ("correct" é o índice da resposta certa: 0, 1, 2 ou 3)
questions = [
    {
        "text": "O que é Segurança Funcional?",
        "options": [
            "Segurança obtida exclusivamente por barreiras físicas.",
            "Parte da segurança que depende do correto funcionamento de sistemas E/E/PE para executar funções de segurança.",
            "Sistema de gestão de qualidade industrial.",
            "Conjunto de procedimentos operacionais."
        ],
        "correct": 1
    },
    {
        "text": "Qual alternativa descreve corretamente a diferença entre Hazard e Risk?",
        "options": [
            "Hazard e Risk possuem o mesmo significado.",
            "Hazard é a consequência; Risk é a causa.",
            "Hazard é a fonte potencial de dano, enquanto Risk combina probabilidade e consequência.",
            "Hazard é um acidente e Risk é sua investigação."
        ],
        "correct": 2
    },
    {
        "text": "Qual norma é especificamente voltada para Safety Instrumented Systems (SIS) na indústria de processo?",
        "options": [
            "IEC 61511",
            "IEC 62061",
            "ISO 13849",
            "EN 50128"
        ],
        "correct": 0
    },
    {
        "text": "Qual destes sistemas é normalmente associado ao SIL 4 no ambiente ferroviário?",
        "options": [
            "Sistema de iluminação",
            "Comunicação ao passageiro",
            "ATP / Interlocking / CBTC Vital Core",
            "Sistema de CFTV"
        ],
        "correct": 2
    },
    {
        "text": "Um equipamento certificado SIL 4 garante que a função de segurança será SIL 4?",
        "options": [
            "Sim",
            "Não"
        ],
        "correct": 1
    },
    {
        "text": "Qual cenário abaixo é um exemplo de Hazard Analysis?",
        "options": [
            "Ocupação de via não detectada",
            "Trem chegando à estação",
            "Comunicação normal entre sistemas",
            "Troca de turno da operação"
        ],
        "correct": 0
    },
    {
        "text": "Qual destes é um exemplo de Segurança Funcional?",
        "options": [
            "Grade de proteção",
            "Cerca física",
            "ATP",
            "Capacete de segurança"
        ],
        "correct": 2
    },
    {
        "text": "Quanto maior o SIL...",
        "options": [
            "Maior a probabilidade de falha",
            "Menor a probabilidade de falha",
            "Menor a redução de risco",
            "Maior o risco residual"
        ],
        "correct": 1
    },
    {
        "text": 'Complete a frase: "Componente SIL 4..."',
        "options": [
            "É sempre mais seguro que qualquer sistema",
            "Garante certificação automática do projeto",
            "Não significa necessariamente Função SIL 4",
            "Elimina a necessidade de V&V"
        ],
        "correct": 2
    }
]

# --- ESTADO EM MEMÓRIA ---
session_id = str(uuid.uuid4())
answers = {}                # key (nome minúsculo) -> {"name": str, "option": int, "elapsed": float}
player_stats = {}           # key (nome minúsculo) -> {"name": str, "score": int, "correct_time": float, "total_time": float, "answered": int}
distance = INITIAL_DISTANCE
current_question_index = 0
question_start_time = time.monotonic()
last_accuracy = None
last_delta = 0.0
last_review = None          # Gabarito da questão anterior
finished = False
show_podium = False         # Controla exibição do pódio no telão (liga automático no fim)


def build_leaderboard():
    """Ordena por maior número de acertos; desempate por menor tempo acumulado nos acertos."""
    ranked = sorted(
        player_stats.values(),
        key=lambda p: (-p["score"], p["correct_time"], p["total_time"], p["name"].lower())
    )
    result = []
    for idx, p in enumerate(ranked, start=1):
        result.append({
            "rank": idx,
            "name": p["name"],
            "score": p["score"],
            "answered": p["answered"],
            "correct_time": round(p["correct_time"], 1),
            "avg_time": round(p["correct_time"] / p["score"], 1) if p["score"] > 0 else None
        })
    return result


@app.get("/", response_class=HTMLResponse)
def player(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="player.html",
        context={}
    )


@app.get("/host", response_class=HTMLResponse)
def host(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="host.html",
        context={}
    )


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={}
    )


@app.get("/api/state")
def get_state():
    """Rota consultada automaticamente pelas 3 telas para manter tudo ao vivo."""
    current_q = None if finished else questions[current_question_index]
    leaderboard = build_leaderboard()
    return JSONResponse({
        "session_id": session_id,
        "question_index": current_question_index,
        "question_number": current_question_index + 1,
        "total_questions": len(questions),
        "question": {
            "text": current_q["text"],
            "options": current_q["options"]
        } if current_q else None,
        "answers_count": len(answers),
        "participants": [a["name"] for a in answers.values()],
        "distance": round(distance, 1),
        "last_accuracy": round(last_accuracy * 100) if last_accuracy is not None else None,
        "last_delta": round(last_delta, 1),
        "last_review": last_review,
        "leaderboard": leaderboard,
        "show_podium": show_podium,
        "finished": finished
    })


@app.post("/answer")
async def answer(
    player_name: str = Form(...),
    option: int = Form(...)
):
    if not finished:
        clean_name = player_name.strip() or "Anônimo"
        key = clean_name.lower()
        elapsed = max(0.01, time.monotonic() - question_start_time)

        # Se o participante ainda não respondeu esta rodada, registra o tempo exato
        if key not in answers:
            answers[key] = {
                "name": clean_name,
                "option": option,
                "elapsed": elapsed
            }
        else:
            # Se reenviar a resposta, atualiza a opção e o novo tempo
            answers[key]["name"] = clean_name
            answers[key]["option"] = option
            answers[key]["elapsed"] = elapsed

    return JSONResponse({"ok": True})


@app.post("/next")
def next_question():
    global distance, current_question_index, answers, last_accuracy, last_delta
    global last_review, finished, question_start_time, show_podium

    if finished:
        return RedirectResponse("/host", status_code=303)

    current_q = questions[current_question_index]
    correct_option = current_q["correct"]
    correct_count = 0

    # Contabiliza pontuação individual e desempate por tempo
    for key, ans in answers.items():
        if key not in player_stats:
            player_stats[key] = {
                "name": ans["name"],
                "score": 0,
                "correct_time": 0.0,
                "total_time": 0.0,
                "answered": 0
            }
        stats = player_stats[key]
        stats["name"] = ans["name"]
        stats["answered"] += 1
        stats["total_time"] += ans["elapsed"]

        if ans["option"] == correct_option:
            correct_count += 1
            stats["score"] += 1
            stats["correct_time"] += ans["elapsed"]

    total_answers = len(answers)
    if total_answers > 0:
        last_accuracy = correct_count / total_answers
        wrong_rate = 1 - last_accuracy

        # Dificuldade Tenso: erro pesa 2x o acerto (equilíbrio em 67%)
        last_delta = (last_accuracy * MAX_GAIN) - (wrong_rate * MAX_PENALTY)
        distance = max(0.0, min(100.0, distance + last_delta))
    else:
        last_delta = 0.0

    # Guarda o gabarito da questão recém-encerrada para exibir no dashboard
    last_review = {
        "number": current_question_index + 1,
        "question_text": current_q["text"],
        "correct_text": current_q["options"][correct_option],
        "correct_count": correct_count,
        "total_answers": total_answers
    }

    answers = {}

    if current_question_index < len(questions) - 1:
        current_question_index += 1
        question_start_time = time.monotonic()
    else:
        finished = True
        show_podium = True

    return RedirectResponse("/host", status_code=303)


@app.post("/toggle-podium")
def toggle_podium():
    global show_podium
    show_podium = not show_podium
    return RedirectResponse("/host", status_code=303)


@app.post("/reset")
def reset_game():
    global session_id, answers, player_stats, distance, current_question_index
    global question_start_time, last_accuracy, last_delta, last_review, finished, show_podium
    session_id = str(uuid.uuid4())
    answers = {}
    player_stats = {}
    distance = INITIAL_DISTANCE
    current_question_index = 0
    question_start_time = time.monotonic()
    last_accuracy = None
    last_delta = 0.0
    last_review = None
    finished = False
    show_podium = False
    return RedirectResponse("/host", status_code=303)


# --- ROTAS DE TESTE RÁPIDO PARA CALIBRAR O TELÃO ---
@app.post("/test/{value}")
def test_distance(value: int):
    global distance
    distance = float(max(0, min(100, value)))
    return RedirectResponse("/host", status_code=303)
