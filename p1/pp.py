import pandas as pd
df = pd.read_csv('resultsDir.txt/zaguan.csv', keep_default_na=False)
s = df[df['Type'].str.contains('TFG', case=False)]['Subjects'].str.split('|').explode()
print(s.value_counts().head(80).to_string())