import duckdb

con = duckdb.connect(".cache/warroom.duckdb", read_only=True)
print(con.sql("""
    select player_name, role, count(*) as games
    from picks
    where team_name = 'Cloud9 Kia'
    group by all
    order by games desc
    limit 6
"""))
print(con.sql("select (select count(*) from games) games, (select count(*) from draft) draft_rows, (select count(*) from picks) picks"))