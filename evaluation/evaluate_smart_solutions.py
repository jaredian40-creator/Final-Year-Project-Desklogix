"""Measures how well Smart Solutions finds the right past fix for a new ticket.

Uses the same rank_similar_tickets() function as the technician workspace, on the
labelled test sets in smart_solutions_dataset.py. No database is needed.

It compares the original matching (no synonyms, 15% threshold) with the current one
(IT synonym list, 20% threshold) on two sets:
  test set     - used while building the synonym list
  held-out set - written before the synonym list and never used to tune it

Run from the project folder:
    python evaluation/evaluate_smart_solutions.py            # summary
    python evaluation/evaluate_smart_solutions.py --details  # every held-out ticket
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smart_solutions import MAX_SUGGESTIONS, SIMILARITY_THRESHOLD, rank_similar_tickets  # noqa: E402
from evaluation.smart_solutions_dataset import HOLDOUT_TICKETS, PAST_TICKETS, TEST_TICKETS  # noqa: E402

ORIGINAL = {'label': 'Original', 'threshold': 0.15, 'use_synonyms': False}
IMPROVED = {'label': 'Improved', 'threshold': SIMILARITY_THRESHOLD, 'use_synonyms': True}
SETS = {'Test set': TEST_TICKETS, 'Held-out set': HOLDOUT_TICKETS}
SWEEP_THRESHOLDS = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40]


def run(tickets=TEST_TICKETS, threshold=SIMILARITY_THRESHOLD, use_synonyms=True):
    """Returns one result per test ticket: the suggestions and where the right fix ranked."""
    results = []
    for ticket in tickets:
        query = f"{ticket['subject']} {ticket['description']}"
        suggestions = rank_similar_tickets(query, PAST_TICKETS, threshold=threshold, limit=MAX_SUGGESTIONS,
                                           use_synonyms=use_synonyms)
        ids = [s['id'] for s in suggestions]
        rank = ids.index(ticket['expected']) + 1 if ticket['expected'] in ids else None
        results.append({**ticket, 'suggestions': suggestions, 'rank': rank})
    return results


def metrics(results):
    """Accuracy figures for tickets that have a right answer, and false alarms for those that do not."""
    matchable = [r for r in results if r['expected'] is not None]
    unmatched = [r for r in results if r['expected'] is None]
    n = len(matchable) or 1

    def hit(k):
        return sum(1 for r in matchable if r['rank'] and r['rank'] <= k) / n

    return {
        'tickets': len(matchable),
        'top1': hit(1),
        'top3': hit(3),
        'top5': hit(MAX_SUGGESTIONS),
        'mrr': sum(1 / r['rank'] for r in matchable if r['rank']) / n,
        'nothing_shown': sum(1 for r in matchable if not r['suggestions']) / n,
        'no_match_tickets': len(unmatched),
        'false_suggestions': (sum(1 for r in unmatched if r['suggestions']) / len(unmatched)) if unmatched else 0.0,
    }


def pct(value):
    return f"{value * 100:5.1f}%"


def print_comparison():
    rows = [
        ('Top-1 accuracy (right fix is the first suggestion)', 'top1', pct),
        ('Top-3 accuracy (right fix in the first 3)', 'top3', pct),
        ('Top-5 accuracy (right fix anywhere in the list)', 'top5', pct),
        ('Mean Reciprocal Rank (1.00 = always first)', 'mrr', lambda v: f"{v:5.2f} "),
        ('No suggestion shown at all', 'nothing_shown', pct),
        ('False suggestions (tickets with no right answer)', 'false_suggestions', pct),
    ]
    for set_name, tickets in SETS.items():
        before = metrics(run(tickets, ORIGINAL['threshold'], ORIGINAL['use_synonyms']))
        after = metrics(run(tickets, IMPROVED['threshold'], IMPROVED['use_synonyms']))
        print(f"\n{set_name}: {before['tickets']} tickets with a right answer, "
              f"{before['no_match_tickets']} with none")
        print(f"  {'':<52}{'Original':>10}{'Improved':>10}")
        for label, key, fmt in rows:
            print(f"  {label:<52}{fmt(before[key]):>10}{fmt(after[key]):>10}")


def print_by_wording():
    print("\nTop-1 accuracy by wording of the new ticket")
    print(f"  {'Set':<14}{'Wording':<12}{'Tickets':>8}{'Original':>10}{'Improved':>10}")
    for set_name, tickets in SETS.items():
        for wording in ('similar', 'different'):
            subset = [t for t in tickets if t['wording'] == wording]
            before = metrics(run(subset, ORIGINAL['threshold'], ORIGINAL['use_synonyms']))
            after = metrics(run(subset, IMPROVED['threshold'], IMPROVED['use_synonyms']))
            print(f"  {set_name:<14}{wording:<12}{before['tickets']:>8}{pct(before['top1']):>10}"
                  f"{pct(after['top1']):>10}")


def print_sweep():
    print("\nEffect of the similarity threshold (improved matching)")
    print(f"  {'Threshold':<11}{'Test Top-1':>11}{'Test false':>12}{'Held-out Top-1':>16}{'Held-out false':>16}")
    for threshold in SWEEP_THRESHOLDS:
        test = metrics(run(TEST_TICKETS, threshold))
        held = metrics(run(HOLDOUT_TICKETS, threshold))
        mark = '  <- current' if abs(threshold - SIMILARITY_THRESHOLD) < 1e-9 else ''
        print(f"  {threshold:<11.0%}{pct(test['top1']):>11}{pct(test['false_suggestions']):>12}"
              f"{pct(held['top1']):>16}{pct(held['false_suggestions']):>16}{mark}")


def print_details(results):
    print("\nEvery held-out ticket (improved matching)")
    for r in results:
        top = r['suggestions'][0] if r['suggestions'] else None
        if r['expected'] is None:
            verdict = 'OK (nothing shown)' if not top else f"FALSE suggestion #{top['id']} ({top['score']}%)"
        elif r['rank'] == 1:
            verdict = f"OK rank 1 ({top['score']}%)"
        elif r['rank']:
            verdict = f"rank {r['rank']} (first was #{top['id']})"
        else:
            verdict = 'MISSED' + (f" (first was #{top['id']})" if top else ' (nothing shown)')
        expected = f"#{r['expected']}" if r['expected'] else '-'
        print(f"  [{r['wording']:<9}] {r['subject'][:42]:<42} expected {expected:<5} {verdict}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--details', action='store_true', help='list the result for every held-out ticket')
    args = parser.parse_args()

    print(f"Smart Solutions evaluation: {len(PAST_TICKETS)} past tickets searched, up to {MAX_SUGGESTIONS} suggestions")
    print(f"Original = no synonyms, 15% threshold.  Improved = IT synonym list, {SIMILARITY_THRESHOLD:.0%} threshold.")
    print_comparison()
    print_by_wording()
    print_sweep()
    if args.details:
        print_details(run(HOLDOUT_TICKETS))


if __name__ == '__main__':
    main()
