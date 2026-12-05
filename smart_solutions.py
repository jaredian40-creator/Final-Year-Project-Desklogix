"""Smart Solutions: finds closed tickets whose fix may solve a new ticket.

Ticket text is first normalised with a small IT synonym list, so different words for
the same thing ("notebook" and "laptop", "wireless" and "Wi-Fi") count as a match.
Tickets are then compared with TF-IDF and cosine similarity.
"""
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Suggestions below this similarity are hidden, and at most this many are shown.
# 20% was chosen with evaluation/evaluate_smart_solutions.py (no false suggestions on the test set).
SIMILARITY_THRESHOLD = 0.20
MAX_SUGGESTIONS = 5

# Each key is the word every phrase in its list is turned into before comparing.
IT_SYNONYMS = {
    # Devices
    'laptop': ['laptop', 'laptops', 'notebook', 'notebooks'],
    'computer': ['computer', 'computers', 'pc', 'pcs', 'desktop', 'workstation', 'machine'],
    'monitor': ['monitor', 'monitors', 'screen', 'screens', 'display', 'displays'],
    'printer': ['printer', 'printers', 'printing', 'print', 'copier', 'photocopier'],
    'keyboard': ['keyboard', 'keyboards', 'keys', 'key', 'typing'],
    'charger': ['charger', 'charging', 'charge', 'adapter', 'power adapter', 'power cable'],
    'battery': ['battery', 'batteries'],

    # Symptoms
    'crash': ['crash', 'crashes', 'crashing', 'crashed', 'shuts down', 'shut down', 'closes by itself',
              'closes on its own', 'closing', 'closes', 'quits', 'quitting', 'exits unexpectedly'],
    'freeze': ['freeze', 'freezes', 'freezing', 'frozen', 'hangs', 'hanging', 'hang', 'not responding',
               'takes forever', 'very slow', 'slow'],
    'flicker': ['flicker', 'flickers', 'flickering', 'blink', 'blinks', 'blinking', 'goes black',
                'going dark', 'goes dark', 'blanking', 'turns off'],
    'bluescreen': ['blue screen', 'bsod', 'stop code', 'memory management', 'memory_management'],
    'locked': ['locked', 'locked out', 'lockout', 'user locked', 'account locked'],

    # Network
    'wifi': ['wifi', 'wi-fi', 'wireless', 'wlan', 'wireless network'],
    'internet': ['internet', 'web page', 'web pages', 'websites', 'website', 'browse', 'browsing', 'offline'],
    'vpn': ['vpn', 'remote access', 'work from home', 'working from home', 'working remotely',
            'work remotely', 'from home', 'from my house'],
    'networkpoint': ['network point', 'network port', 'lan port', 'ethernet port', 'ethernet', 'lan',
                     'wired connection', 'cable connection', 'data point'],
    'shareddrive': ['shared drive', 'network drive', 'shared folder', 'team folder', 'department folder',
                    's: drive', 'mapped drive'],

    # Software
    # The Outlook app is kept apart from "email" in general, so e-mail signature or
    # scan-to-email tickets are not matched with Outlook crashes
    'outlook': ['outlook', 'microsoft outlook', 'email app', 'mail app', 'email client', 'mail client',
                'mail program', 'email program'],
    'email': ['email', 'e-mail', 'emails', 'mail', 'mailbox', 'inbox'],
    'excel': ['excel', 'spreadsheet', 'spreadsheets', 'workbook', 'workbooks'],
    'pdf': ['pdf', 'pdfs', 'acrobat', 'acrobat reader'],
    'meetingapp': ['teams', 'microsoft teams', 'video call', 'video calls', 'meeting app', 'meeting software',
                   'online meeting', 'online meetings'],
    'antivirus': ['antivirus', 'anti-virus', 'virus protection', 'security software', 'virus'],
    'licence': ['licence', 'license', 'licences', 'licenses', 'subscription', 'expired', 'run out', 'ran out'],

    # ERP
    'erp': ['erp', 'sap', 'oracle erp'],
    'login': ['login', 'log in', 'logon', 'log on', 'sign in', 'signin', 'sign-in'],
    'invoice': ['invoice', 'invoices', 'bill', 'bills', 'billing', 'billed'],
    'finance': ['finance', 'accounts', 'accounting'],
    'inventory': ['inventory', 'stock', 'stock levels'],
    'sales': ['sales', 'revenue'],
    'newstaff': ['new staff', 'new staff member', 'new employee', 'new hire', 'new joiner', 'intern',
                 'new buyer', 'new user'],
}

# Longest phrases first, so "power adapter" is replaced before "adapter"
_PHRASES = sorted(((phrase, word) for word, phrases in IT_SYNONYMS.items() for phrase in phrases),
                  key=lambda pair: len(pair[0]), reverse=True)
_PATTERN = re.compile(r'(?<![\w-])(' + '|'.join(re.escape(p) for p, _ in _PHRASES) + r')(?![\w-])')
_LOOKUP = dict(_PHRASES)


def normalise_text(text):
    """Lower-cases the text and swaps every known synonym for its main word."""
    return _PATTERN.sub(lambda m: _LOOKUP[m.group(1)], (text or '').lower())


def rank_similar_tickets(query_text, past_tickets, threshold=SIMILARITY_THRESHOLD, limit=MAX_SUGGESTIONS,
                         use_synonyms=True):
    """Ranks closed tickets by TF-IDF cosine similarity to the query (subject + description).

    use_synonyms=False gives the original matching without the synonym list (for comparison).
    """
    if not past_tickets:
        return []
    prepare = normalise_text if use_synonyms else (lambda text: (text or '').lower())

    past_texts = []
    for t in past_tickets:
        t_sub = t.get('subject') or ''
        t_desc = t.get('description') or ''
        past_texts.append(prepare(f"{t_sub} {t_desc}"))

    # TF-IDF & Cosine Similarity calculation
    vectorizer = TfidfVectorizer(stop_words='english')
    try:
        tfidf_matrix = vectorizer.fit_transform([prepare(query_text)] + past_texts)
    except ValueError:
        # Every word was a stop word, so there is nothing to compare
        return []
    similarity_scores = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:]).flatten()

    results = []
    for idx, score in enumerate(similarity_scores):
        if score > threshold:
            results.append({
                'id': past_tickets[idx]['id'],
                'subject': past_tickets[idx]['subject'],
                'solution': past_tickets[idx]['solution'],
                'score': round(score * 100, 1)
            })

    return sorted(results, key=lambda x: x['score'], reverse=True)[:limit]
