import time

import matplotlib.pyplot as plt
import pandas as pd
import requests

MIN_GAMES = 5

username = input("Enter your Chess.com username: ").strip()
email = input("Enter your email (for Chess.com API header): ").strip()
headers = {'User-Agent': f'WhyDidILose (contact: {email})'}

print(f"\nFinding your games for {username}...")
url = f"https://api.chess.com/pub/player/{username}/games/archives"
r = requests.get(url, headers=headers, timeout=15)
if r.status_code != 200:
    raise SystemExit(f"Chess.com returned {r.status_code}. Check the username and try again.")

archives = r.json()['archives']

print(f"Found {len(archives)} monthly archives. Downloading your games...")
dfs = []
for i, archive in enumerate(archives):
    print(f"Downloading {i + 1}/{len(archives)}...")
    try:
        r_archive = requests.get(archive, headers=headers, timeout=30)
    except requests.exceptions.RequestException:
        print("  Slow response, retrying...")
        time.sleep(2)
        try:
            r_archive = requests.get(archive, headers=headers, timeout=30)
        except requests.exceptions.RequestException:
            print("  Skipped this month (timed out).")
            continue

    if r_archive.status_code == 200:
        dfs.append(pd.json_normalize(r_archive.json()['games']))
    time.sleep(0.3)

if not dfs:
    raise SystemExit("No games downloaded.")

print("Working on your data...")

df = pd.concat(dfs, ignore_index=True)
# Keep standard chess only (no Chess960, bughouse, etc.)
df = df[df['rules'] == 'chess'].copy()

is_white = df['white.username'].str.lower() == username.lower()
df['my_color'] = is_white.map({True: 'white', False: 'black'})

my_result = df['white.result'].where(is_white, df['black.result'])
draw_results = ['stalemate', 'agreed', 'repetition', 'insufficient', '50move', 'timevsinsufficient']
df['result'] = 0.0
df.loc[my_result.isin(draw_results), 'result'] = 0.5
df.loc[my_result == 'win', 'result'] = 1.0

df['my_rating'] = df['white.rating'].where(is_white, df['black.rating'])
df['opponent.rating'] = df['black.rating'].where(is_white, df['white.rating'])
df['opponent.username'] = df['black.username'].where(is_white, df['white.username'])

df['eco'] = (
    df['eco']
    .str.replace('https://www.chess.com/openings/', '', regex=False)
    .str.replace('-', ' ', regex=False)
)

# Group variations under their opening, e.g. "Caro Kann Defense Advance..." -> "Caro Kann Defense"
family = df['eco'].str.extract(r'^(.*?(?:Defense|Opening|Game|Gambit|System|Attack))', expand=False)
df['opening'] = family.fillna(df['eco'])

cols_to_keep = [
    'url', 'rated', 'time_class', 'eco', 'opening', 'my_color',
    'my_rating', 'result', 'opponent.username', 'opponent.rating',
]
df[cols_to_keep].to_excel('archive.xlsx', index=False)

print("Analyzing your openings...\n")

summary = (
    df.groupby(['my_color', 'opening'])
    .agg(
        games=('result', 'count'),
        wins=('result', lambda s: (s == 1).sum()),
    )
    .reset_index()
)
summary['win_pct'] = (summary['wins'] / summary['games'] * 100).round(1)
summary = summary[summary['games'] >= MIN_GAMES]

if summary.empty:
    raise SystemExit(f"No opening has {MIN_GAMES}+ games yet. Lower MIN_GAMES.")

# One ranking per color, best to worst
for color in ['white', 'black']:
    ranking = summary[summary['my_color'] == color].sort_values(
        by=['win_pct', 'games'], ascending=False
    )
    print(f"\n=== {color.upper()}: best to worst")
    print(ranking[['opening', 'games', 'wins', 'win_pct']].to_string(index=False))

# Chart: up to 8 most played openings for each color
fig, axes = plt.subplots(2, 1, figsize=(10, 10))
for ax, color in zip(axes, ['white', 'black']):
    top = (
        summary[summary['my_color'] == color]
        .nlargest(8, 'games')
        .sort_values('win_pct')
    )
    labels = top['opening'] + ' (' + top['games'].astype(str) + ' games)'
    ax.barh(labels, top['win_pct'])
    ax.set_title(f'My win % as {color}')
    ax.set_xlim(0, 100)

plt.tight_layout()
plt.savefig('openings.png', dpi=200)
print("\nSaved chart to openings.png and games to archive.xlsx")