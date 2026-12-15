# Browser checks

These open the site in a real Chrome. They use their own empty database, never `db.sqlite3`. They are not part of `manage.py test`, and Playwright is not in `requirements.txt`, because the site does not need it.

```powershell
pip install playwright
python manage.py test dev -p "browser_*.py"
```

Real phone alerts are not checked here. Test them by hand with the list in step 8 of `DEPLOY_PYTHONANYWHERE.md`.

Set `SCREENSHOTS` to a folder to also save pictures of the pages.
