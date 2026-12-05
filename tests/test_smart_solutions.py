"""Smart Solutions ranking and its evaluation on the labelled test set."""
from evaluation.evaluate_smart_solutions import metrics, run
from evaluation.smart_solutions_dataset import HOLDOUT_TICKETS, PAST_TICKETS, TEST_TICKETS
from smart_solutions import SIMILARITY_THRESHOLD, normalise_text, rank_similar_tickets
from tests.conftest import login_as

PAST = [
    {'id': 1, 'subject': 'Printer paper jam', 'description': 'Paper stuck in tray', 'solution': 'Cleared tray'},
    {'id': 2, 'subject': 'Outlook crashing', 'description': 'Email client closes', 'solution': 'Disabled add-in'},
]


def test_best_match_comes_first_with_its_solution():
    results = rank_similar_tickets('printer paper jam again', PAST)
    assert results[0]['id'] == 1
    assert results[0]['solution'] == 'Cleared tray'
    assert 0 < results[0]['score'] <= 100


def test_unrelated_ticket_gets_no_suggestions():
    assert rank_similar_tickets('payslip missing in HR portal', PAST) == []


def test_only_stop_words_returns_empty_instead_of_crashing():
    assert rank_similar_tickets('it is not', PAST) == []


def test_at_most_five_suggestions():
    past = [{'id': i, 'subject': f'printer jam {i}', 'description': '', 'solution': 's'} for i in range(10)]
    assert len(rank_similar_tickets('printer jam', past)) == 5


def test_no_past_tickets():
    assert rank_similar_tickets('printer jam', []) == []


def test_api_returns_ranked_suggestions(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    fake_db.rows = [{'subject': 'Printer paper jam', 'description': 'Paper stuck', 'id': 1, 'solution': 'Cleared tray'}]
    data = client.get('/api/smart_solutions/5').get_json()
    assert data[0]['solution'] == 'Cleared tray'


def test_dataset_labels_point_at_real_past_tickets():
    ids = {t['id'] for t in PAST_TICKETS}
    assert all(t['expected'] in ids for t in TEST_TICKETS if t['expected'] is not None)


def test_dataset_labels_point_at_real_past_tickets_in_held_out_set():
    ids = {t['id'] for t in PAST_TICKETS}
    assert all(t['expected'] in ids for t in HOLDOUT_TICKETS if t['expected'] is not None)


# --- Synonyms ---

def test_synonyms_map_to_one_word():
    assert normalise_text('Notebook not charging') == 'laptop not charger'
    assert normalise_text('Wireless keeps dropping') == normalise_text('Wi-Fi keeps dropping')
    assert normalise_text('Locked out of SAP') == 'locked of erp'


def test_longer_phrase_wins_over_shorter_one():
    assert normalise_text('the power adapter') == 'the charger'
    assert normalise_text('blue screen') == 'bluescreen'


def test_synonyms_only_match_whole_words():
    # "lan" must not change "plan", and "key" must not change "keyword"
    assert normalise_text('plan the keyword') == 'plan the keyword'


def test_outlook_kept_apart_from_general_email():
    assert normalise_text('Outlook') != normalise_text('email')


def test_different_wording_is_matched_with_synonyms():
    past = [{'id': 1, 'subject': 'Laptop not charging', 'description': 'Battery stays at 0%', 'solution': 'New charger'}]
    assert rank_similar_tickets('Notebook power adapter issue', past, use_synonyms=False) == []
    assert rank_similar_tickets('Notebook power adapter issue', past)[0]['id'] == 1


def test_threshold_is_twenty_percent():
    assert SIMILARITY_THRESHOLD == 0.20


# --- Evaluation results ---

def test_improved_matching_on_test_set():
    m = metrics(run(TEST_TICKETS))
    assert m['top1'] >= 0.95
    assert m['false_suggestions'] == 0.0


def test_improved_matching_beats_original_on_held_out_set():
    before = metrics(run(HOLDOUT_TICKETS, threshold=0.15, use_synonyms=False))
    after = metrics(run(HOLDOUT_TICKETS))
    assert after['top1'] > before['top1']
    assert after['false_suggestions'] < before['false_suggestions']
    assert after['top1'] >= 0.9
