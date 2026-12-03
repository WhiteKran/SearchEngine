"""Top-level agent loop wiring planner, explorer, and composer."""

from pathlib import Path
from time import perf_counter

from lore.composer import AnswerComposer
from lore.explorer import Explorer
from lore.planner import Planner


def inspectable_state(question, plan, explorer, result, weighted, rebuild):
    """Bundle percepts, actions, state, and environment effects for review.

    Purpose:
        Make one run auditable without reading source code.

    Pseudocode:
        return {
          percepts: question, terms, corpus size, map/rebuild flags,
          available_actions: from result,
          relevant_state: plan, seeds, inspected files, visits, neighbors,
          environment_effects: map path, visits incremented, map written,
          terminal_condition: result status
        }
    """
    return {
        "percepts": {
            "question": question,
            "query_terms": plan["terms"],
            "indexed_documents": len(explorer.docs),
            "map_exists_before_query": explorer.map_path.exists(),
            "rebuild_requested": rebuild,
            "weighted_ranking": weighted,
        },
        "available_actions": result.get("available_actions", []),
        "relevant_state": {
            "plan": plan,
            "seeds_considered": result.get("seeds", []),
            "inspected_files": result.get("inspected", []),
            "visit_counts": {
                name: explorer.docs[name]["visits"]
                for name in result.get("inspected", [])
                if name in explorer.docs
            },
            "graph_neighbors": {
                name: sorted(explorer.edges[name])
                for name in result.get("inspected", [])
                if name in explorer.edges
            },
        },
        "environment_effects": {
            "map_path": str(explorer.map_path),
            "visits_incremented_for": result.get("inspected", []),
            "map_written": True,
            "corpus_files_modified": False,
        },
        "terminal_condition": result["status"],
    }


def run_agent(
    question,
    corpus=Path("sample"),
    map_path=Path("map.json"),
    rebuild=False,
    weighted=True,
    mode="auto",
    model=None,
    compose_answer=True,
    llm_timeout=300,
    on_round=None,
    step_delay=0.0,
):
    """Run one complete planner-explorer loop for a question.

    Purpose:
        Single callable used by CLI, automated tests, and baseline measurement.
        Live LLM composition stays optional and off by default.

    Pseudocode:
        validate corpus dir and map path (map must stay outside corpus)
        plan = Planner.plan(question, mode)
        explorer = Explorer(corpus, map, rebuild)
        result = Planner.run(plan, explorer, weighted, on_round, step_delay)
        explorer.save()
        if compose_answer:
            answer = LLM compose if model and evidence else deterministic compose
        return payload with answer, status, rounds, metrics, inspection
    """
    start = perf_counter()
    if not Path(corpus).is_dir():
        raise ValueError("Corpus directory does not exist.")
    corpus = Path(corpus)
    map_path = Path(map_path)
    if map_path.resolve().is_relative_to(corpus.resolve()):
        raise ValueError("Keep the map outside the lore corpus.")
    planner = Planner()
    plan = planner.plan(question, mode)
    explorer = Explorer(corpus, map_path, rebuild)
    result = planner.run(
        plan,
        explorer,
        weighted=weighted,
        on_round=on_round,
        step_delay=step_delay,
    )
    explorer.save()
    composer = AnswerComposer()
    answer_mode = "compiled"
    if compose_answer:
        if model and result["results"]:
            answer = composer.compose_with_model(
                model,
                question,
                result["results"],
                rules=plan["rules_lookup"],
                evaluate=bool(plan.get("evaluate_lookup")),
                catalog=bool(plan.get("catalog_lookup")),
                count=bool(plan.get("count_lookup")),
                timeout=llm_timeout,
            )
            answer_mode = "llm"
        else:
            answer = composer.compose(plan, result)
    else:
        answer = None
    return {
        "answer": answer,
        "answer_mode": answer_mode,
        "question": question,
        "plan": plan,
        "status": result["status"],
        "rounds": result["rounds"],
        "inspected": result["inspected"],
        "results": result["results"],
        "indexed_documents": len(explorer.docs),
        "elapsed_ms": round((perf_counter() - start) * 1000, 2),
        "graph_visits": len(result["inspected"]),
        "inspection": inspectable_state(
            question, plan, explorer, result, weighted, rebuild
        ),
    }
