#!/usr/bin/env python3
import json
import sqlite3
import os
import re
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'recipes.db')


def parse_amount(amount_str):
    if amount_str is None:
        return None, None
    s = str(amount_str).strip()
    match = re.match(r'^([\d.]+)', s)
    if match:
        try:
            return float(match.group(1)), s
        except (ValueError, TypeError):
            return None, s
    return None, s


def format_amount(amount_value, amount_str, scale):
    if amount_value is None:
        return amount_str
    scaled = amount_value * scale
    if scaled == int(scaled):
        int_val = int(scaled)
        match = re.match(r'^([\d.]+)(.*)', str(amount_str))
        if match and match.group(2):
            return f"{int_val}{match.group(2).strip()}"
        return f"{int_val}"
    else:
        match = re.match(r'^([\d.]+)(.*)', str(amount_str))
        if match and match.group(2):
            return f"{scaled:.1f}{match.group(2).strip()}"
        return f"{scaled:.1f}"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute('''
        CREATE TABLE IF NOT EXISTS recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            time INTEGER NOT NULL,
            servings INTEGER NOT NULL,
            image_url TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS ingredients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            amount TEXT NOT NULL,
            unit TEXT NOT NULL,
            calories_per_100g REAL,
            FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE CASCADE
        )
    ''')

    try:
        c.execute('ALTER TABLE ingredients RENAME COLUMN amount TO amount_old')
        c.execute('ALTER TABLE ingredients ADD COLUMN amount TEXT NOT NULL DEFAULT ""')
        c.execute('UPDATE ingredients SET amount = CAST(amount_old AS TEXT)')
        c.execute('ALTER TABLE ingredients DROP COLUMN amount_old')
    except sqlite3.OperationalError:
        pass

    c.execute('''
        CREATE TABLE IF NOT EXISTS steps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id INTEGER NOT NULL,
            step_order INTEGER NOT NULL,
            description TEXT NOT NULL,
            FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS shopping_list (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ingredient_name TEXT NOT NULL,
            amount REAL NOT NULL,
            unit TEXT NOT NULL,
            checked INTEGER DEFAULT 0,
            source_recipes TEXT DEFAULT '[]'
        )
    ''')

    try:
        c.execute('''
            CREATE VIRTUAL TABLE IF NOT EXISTS recipes_fts USING fts5(
                name,
                ingredients,
                steps,
                content=''
            )
        ''')
    except sqlite3.OperationalError:
        pass

    conn.commit()
    conn.close()


def dict_factory(cursor, row):
    d = {}
    for idx, col in enumerate(cursor.description):
        d[col[0]] = row[idx]
    return d


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = dict_factory
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def update_fts(conn, recipe_id, delete=False):
    if delete:
        conn.execute('DELETE FROM recipes_fts WHERE rowid = ?', (recipe_id,))
        return

    c = conn.cursor()
    recipe = conn.execute('SELECT * FROM recipes WHERE id = ?', (recipe_id,)).fetchone()
    if not recipe:
        return

    ingredients = conn.execute(
        'SELECT name FROM ingredients WHERE recipe_id = ?', (recipe_id,)
    ).fetchall()
    steps = conn.execute(
        'SELECT description FROM steps WHERE recipe_id = ? ORDER BY step_order', (recipe_id,)
    ).fetchall()

    ingredients_text = ' '.join([i['name'] for i in ingredients])
    steps_text = ' '.join([s['description'] for s in steps])

    existing = conn.execute('SELECT rowid FROM recipes_fts WHERE rowid = ?', (recipe_id,)).fetchone()
    if existing:
        conn.execute(
            'UPDATE recipes_fts SET name = ?, ingredients = ?, steps = ? WHERE rowid = ?',
            (recipe['name'], ingredients_text, steps_text, recipe_id)
        )
    else:
        conn.execute(
            'INSERT INTO recipes_fts (rowid, name, ingredients, steps) VALUES (?, ?, ?, ?)',
            (recipe_id, recipe['name'], ingredients_text, steps_text)
        )


class RecipeHandler(BaseHTTPRequestHandler):
    def _set_headers(self, status=200, content_type='application/json'):
        self.send_response(status)
        self.send_header('Content-type', content_type)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_OPTIONS(self):
        self._set_headers()

    def _read_body(self):
        content_length = int(self.headers.get('Content-Length', 0))
        if content_length == 0:
            return {}
        body = self.rfile.read(content_length)
        return json.loads(body.decode('utf-8'))

    def _send_json(self, data, status=200):
        self._set_headers(status)
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode('utf-8'))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        try:
            if path == '/' or path == '/index.html':
                self._serve_static('index.html')
            elif path == '/style.css':
                self._serve_static('style.css', 'text/css')
            elif path == '/app.js':
                self._serve_static('app.js', 'application/javascript')
            elif path == '/api/recipes':
                self._get_recipes(query)
            elif path.startswith('/api/recipes/'):
                recipe_id = int(path.split('/')[-1])
                self._get_recipe_detail(recipe_id, query)
            elif path == '/api/categories':
                self._get_categories()
            elif path == '/api/shopping-list':
                self._get_shopping_list()
            elif path == '/api/shopping-list/export':
                self._export_shopping_list()
            else:
                self._send_json({'error': 'Not found'}, 404)
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
            self._send_json({'error': str(e)}, 500)

    def _serve_static(self, filename, content_type='text/html'):
        static_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
        if not os.path.exists(static_path):
            self._send_json({'error': 'File not found'}, 404)
            return
        self._set_headers(200, content_type)
        with open(static_path, 'rb') as f:
            self.wfile.write(f.read())

    def _get_recipes(self, query):
        conn = get_conn()
        c = conn.cursor()

        sql = 'SELECT DISTINCT r.* FROM recipes r'
        params = []
        where_clauses = []
        use_fts = False

        if 'search' in query and query['search'][0]:
            search_term = query['search'][0]
            is_ascii = all(ord(c) < 128 for c in search_term)

            if is_ascii:
                try:
                    test_sql = 'SELECT 1 FROM recipes_fts WHERE recipes_fts MATCH ? LIMIT 1'
                    c.execute(test_sql, (f'"{search_term}"',))
                    use_fts = True
                    sql += ' JOIN recipes_fts fts ON r.id = fts.rowid'
                    where_clauses.append('recipes_fts MATCH ?')
                    params.append(f'"{search_term}"')
                except sqlite3.OperationalError:
                    where_clauses.append('''
                        (r.name LIKE ? OR EXISTS (
                            SELECT 1 FROM ingredients i WHERE i.recipe_id = r.id AND i.name LIKE ?
                        ) OR EXISTS (
                            SELECT 1 FROM steps s WHERE s.recipe_id = r.id AND s.description LIKE ?
                        ))
                    ''')
                    like_term = f'%{search_term}%'
                    params.extend([like_term, like_term, like_term])
            else:
                where_clauses.append('''
                    (r.name LIKE ? OR EXISTS (
                        SELECT 1 FROM ingredients i WHERE i.recipe_id = r.id AND i.name LIKE ?
                    ) OR EXISTS (
                        SELECT 1 FROM steps s WHERE s.recipe_id = r.id AND s.description LIKE ?
                    ))
                ''')
                like_term = f'%{search_term}%'
                params.extend([like_term, like_term, like_term])

        if 'category' in query and query['category'][0]:
            where_clauses.append('r.category = ?')
            params.append(query['category'][0])

        if where_clauses:
            sql += ' WHERE ' + ' AND '.join(where_clauses)

        sql += ' ORDER BY r.created_at DESC'

        recipes = c.execute(sql, params).fetchall()

        for recipe in recipes:
            ingredients = conn.execute(
                'SELECT * FROM ingredients WHERE recipe_id = ?', (recipe['id'],)
            ).fetchall()

            for ing in ingredients:
                amount_value, amount_str = parse_amount(ing['amount'])
                ing['amount_value'] = amount_value
                ing['amount_str'] = amount_str

            recipe['ingredients'] = ingredients

            total_calories = 0
            has_calories = False
            for ing in ingredients:
                if ing['calories_per_100g'] is not None and ing['amount_value'] is not None:
                    if ing['unit'] == 'g' or ing['unit'] == 'ml':
                        total_calories += (ing['amount_value'] / 100) * ing['calories_per_100g']
                        has_calories = True

            if has_calories:
                recipe['total_calories'] = round(total_calories, 1)
                recipe['calories_per_serving'] = round(total_calories / recipe['servings'], 1) if recipe['servings'] > 0 else 0
            else:
                recipe['total_calories'] = None
                recipe['calories_per_serving'] = None

        conn.close()
        self._send_json(recipes)

    def _get_recipe_detail(self, recipe_id, query=None):
        conn = get_conn()
        recipe = conn.execute('SELECT * FROM recipes WHERE id = ?', (recipe_id,)).fetchone()
        if not recipe:
            conn.close()
            self._send_json({'error': 'Recipe not found'}, 404)
            return

        ingredients = conn.execute(
            'SELECT * FROM ingredients WHERE recipe_id = ?', (recipe_id,)
        ).fetchall()
        steps = conn.execute(
            'SELECT * FROM steps WHERE recipe_id = ? ORDER BY step_order', (recipe_id,)
        ).fetchall()

        target_servings = None
        scale = 1.0
        if query and 'servings' in query:
            try:
                target_servings = int(query['servings'][0])
                if recipe['servings'] > 0:
                    scale = target_servings / recipe['servings']
            except (ValueError, TypeError):
                pass

        for ing in ingredients:
            amount_value, amount_str = parse_amount(ing['amount'])
            ing['amount_value'] = amount_value
            ing['amount_str'] = format_amount(amount_value, amount_str, scale)
            if amount_value is not None:
                ing['amount_value'] = round(amount_value * scale, 3)

        recipe['ingredients'] = ingredients
        recipe['steps'] = steps

        total_calories = 0
        has_calories = False
        for ing in ingredients:
            if ing['calories_per_100g'] is not None and ing['amount_value'] is not None:
                if ing['unit'] == 'g' or ing['unit'] == 'ml':
                    total_calories += (ing['amount_value'] / 100) * ing['calories_per_100g']
                    has_calories = True

        if has_calories:
            recipe['total_calories'] = round(total_calories, 1)
            recipe['calories_per_serving'] = round(total_calories / (target_servings or recipe['servings']), 1) if (target_servings or recipe['servings']) > 0 else 0
        else:
            recipe['total_calories'] = None
            recipe['calories_per_serving'] = None

        conn.close()
        self._send_json(recipe)

    def _get_categories(self):
        conn = get_conn()
        categories = conn.execute(
            'SELECT DISTINCT category FROM recipes ORDER BY category'
        ).fetchall()
        conn.close()
        self._send_json([c['category'] for c in categories])

    def _get_shopping_list(self):
        conn = get_conn()
        items = conn.execute(
            'SELECT * FROM shopping_list ORDER BY checked, ingredient_name'
        ).fetchall()
        for item in items:
            item['source_recipes'] = json.loads(item['source_recipes'] or '[]')
        conn.close()
        self._send_json(items)

    def _export_shopping_list(self):
        conn = get_conn()
        items = conn.execute(
            'SELECT * FROM shopping_list ORDER BY checked, ingredient_name'
        ).fetchall()
        conn.close()

        lines = ['=== 购物清单 ===\n']
        unchecked = [i for i in items if not i['checked']]
        checked = [i for i in items if i['checked']]

        if unchecked:
            lines.append('待购买：')
            for item in unchecked:
                sources = json.loads(item['source_recipes'] or '[]')
                source_str = f" (来自: {', '.join(sources)})" if sources else ''
                amount = item['amount']
                if amount == int(amount):
                    amount = int(amount)
                lines.append(f'  [ ] {item["ingredient_name"]}: {amount} {item["unit"]}{source_str}')

        if checked:
            lines.append('\n已购买：')
            for item in checked:
                sources = json.loads(item['source_recipes'] or '[]')
                source_str = f" (来自: {', '.join(sources)})" if sources else ''
                amount = item['amount']
                if amount == int(amount):
                    amount = int(amount)
                lines.append(f'  [x] {item["ingredient_name"]}: {amount} {item["unit"]}{source_str}')

        content = '\n'.join(lines)
        self._set_headers(200, 'text/plain; charset=utf-8')
        self.wfile.write(content.encode('utf-8'))

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path

        try:
            if path == '/api/recipes':
                self._create_recipe()
            elif path == '/api/shopping-list/add':
                self._add_to_shopping_list()
            elif path == '/api/shopping-list':
                self._add_manual_item()
            elif path == '/api/shopping-list/clear':
                self._clear_shopping_list()
            elif path == '/api/shopping-list/merge':
                self._merge_shopping_items()
            else:
                self._send_json({'error': 'Not found'}, 404)
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
            self._send_json({'error': str(e)}, 500)

    def _create_recipe(self):
        data = self._read_body()
        required = ['name', 'category', 'difficulty', 'time', 'servings', 'ingredients', 'steps']
        for field in required:
            if field not in data:
                self._send_json({'error': f'Missing field: {field}'}, 400)
                return

        conn = get_conn()
        c = conn.cursor()

        c.execute('''
            INSERT INTO recipes (name, category, difficulty, time, servings, image_url)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            data['name'], data['category'], data['difficulty'],
            data['time'], data['servings'], data.get('image_url', '')
        ))
        recipe_id = c.lastrowid

        for idx, ing in enumerate(data['ingredients']):
            amount_str = str(ing['amount']).strip()
            c.execute('''
                INSERT INTO ingredients (recipe_id, name, amount, unit, calories_per_100g)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                recipe_id, ing['name'].strip(), amount_str,
                ing['unit'], ing.get('calories_per_100g')
            ))

        for idx, step in enumerate(data['steps']):
            c.execute('''
                INSERT INTO steps (recipe_id, step_order, description)
                VALUES (?, ?, ?)
            ''', (recipe_id, idx + 1, step))

        update_fts(conn, recipe_id)

        conn.commit()
        conn.close()
        self._send_json({'id': recipe_id, 'message': 'Recipe created'}, 201)

    def _add_to_shopping_list(self):
        data = self._read_body()
        if 'items' not in data:
            self._send_json({'error': 'Missing items'}, 400)
            return

        recipe_name = data.get('recipe_name', '')
        servings_scale = data.get('servings_scale', 1.0)

        conn = get_conn()
        c = conn.cursor()

        for item in data['items']:
            name = item['name'].strip()
            amount_value, _ = parse_amount(item['amount'])
            if amount_value is None:
                continue
            amount = amount_value * servings_scale
            unit = item['unit'].strip()

            existing = c.execute(
                'SELECT * FROM shopping_list WHERE ingredient_name = ? AND unit = ?',
                (name, unit)
            ).fetchone()

            if existing:
                new_amount = existing['amount'] + amount
                sources = json.loads(existing['source_recipes'] or '[]')
                if recipe_name and recipe_name not in sources:
                    sources.append(recipe_name)
                c.execute(
                    'UPDATE shopping_list SET amount = ?, source_recipes = ? WHERE id = ?',
                    (new_amount, json.dumps(sources, ensure_ascii=False), existing['id'])
                )
            else:
                sources = [recipe_name] if recipe_name else []
                c.execute('''
                    INSERT INTO shopping_list (ingredient_name, amount, unit, source_recipes)
                    VALUES (?, ?, ?, ?)
                ''', (name, amount, unit, json.dumps(sources, ensure_ascii=False)))

        conn.commit()
        conn.close()
        self._send_json({'message': 'Items added to shopping list'})

    def _add_manual_item(self):
        data = self._read_body()
        required = ['ingredient_name', 'amount', 'unit']
        for field in required:
            if field not in data:
                self._send_json({'error': f'Missing field: {field}'}, 400)
                return

        conn = get_conn()
        c = conn.cursor()

        name = data['ingredient_name'].strip()
        amount = float(data['amount'])
        unit = data['unit'].strip()

        existing = c.execute(
            'SELECT * FROM shopping_list WHERE ingredient_name = ? AND unit = ?',
            (name, unit)
        ).fetchone()

        if existing:
            new_amount = existing['amount'] + amount
            c.execute(
                'UPDATE shopping_list SET amount = ? WHERE id = ?',
                (new_amount, existing['id'])
            )
            item_id = existing['id']
        else:
            c.execute('''
                INSERT INTO shopping_list (ingredient_name, amount, unit)
                VALUES (?, ?, ?)
            ''', (name, amount, unit))
            item_id = c.lastrowid

        conn.commit()
        conn.close()
        self._send_json({'id': item_id, 'message': 'Item added'})

    def _clear_shopping_list(self):
        conn = get_conn()
        conn.execute('DELETE FROM shopping_list')
        conn.commit()
        conn.close()
        self._send_json({'message': 'Shopping list cleared'})

    def _merge_shopping_items(self):
        data = self._read_body()
        if 'item_ids' not in data or len(data['item_ids']) < 2:
            self._send_json({'error': '请选择至少2条记录进行合并'}, 400)
            return

        item_ids = sorted([int(i) for i in data['item_ids']])
        keep_id = item_ids[0]
        merge_ids = item_ids[1:]

        conn = get_conn()
        c = conn.cursor()

        keep_item = c.execute('SELECT * FROM shopping_list WHERE id = ?', (keep_id,)).fetchone()
        if not keep_item:
            conn.close()
            self._send_json({'error': '记录不存在'}, 404)
            return

        total_amount = keep_item['amount']
        all_sources = json.loads(keep_item['source_recipes'] or '[]')
        checked = keep_item['checked']

        for mid in merge_ids:
            item = c.execute('SELECT * FROM shopping_list WHERE id = ?', (mid,)).fetchone()
            if item:
                total_amount += item['amount']
                sources = json.loads(item['source_recipes'] or '[]')
                for s in sources:
                    if s not in all_sources:
                        all_sources.append(s)
                if item['checked']:
                    checked = 1
                c.execute('DELETE FROM shopping_list WHERE id = ?', (mid,))

        c.execute(
            'UPDATE shopping_list SET amount = ?, source_recipes = ?, checked = ? WHERE id = ?',
            (total_amount, json.dumps(all_sources, ensure_ascii=False), checked, keep_id)
        )

        conn.commit()
        conn.close()
        self._send_json({'id': keep_id, 'message': '合并成功'})

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path.startswith('/api/recipes/'):
                recipe_id = int(path.split('/')[-1])
                self._update_recipe(recipe_id)
            elif path.startswith('/api/shopping-list/'):
                item_id = int(path.split('/')[-1])
                self._update_shopping_item(item_id)
            elif path == '/api/shopping-list/toggle-all':
                self._toggle_all_items()
            else:
                self._send_json({'error': 'Not found'}, 404)
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
            self._send_json({'error': str(e)}, 500)

    def _update_recipe(self, recipe_id):
        data = self._read_body()
        conn = get_conn()
        c = conn.cursor()

        existing = c.execute('SELECT * FROM recipes WHERE id = ?', (recipe_id,)).fetchone()
        if not existing:
            conn.close()
            self._send_json({'error': 'Recipe not found'}, 404)
            return

        c.execute('''
            UPDATE recipes SET name = ?, category = ?, difficulty = ?, time = ?, servings = ?, image_url = ?
            WHERE id = ?
        ''', (
            data.get('name', existing['name']),
            data.get('category', existing['category']),
            data.get('difficulty', existing['difficulty']),
            data.get('time', existing['time']),
            data.get('servings', existing['servings']),
            data.get('image_url', existing['image_url']),
            recipe_id
        ))

        if 'ingredients' in data:
            c.execute('DELETE FROM ingredients WHERE recipe_id = ?', (recipe_id,))
            for ing in data['ingredients']:
                amount_str = str(ing['amount']).strip()
                c.execute('''
                    INSERT INTO ingredients (recipe_id, name, amount, unit, calories_per_100g)
                    VALUES (?, ?, ?, ?, ?)
                ''', (
                    recipe_id, ing['name'].strip(), amount_str,
                    ing['unit'], ing.get('calories_per_100g')
                ))

        if 'steps' in data:
            c.execute('DELETE FROM steps WHERE recipe_id = ?', (recipe_id,))
            for idx, step in enumerate(data['steps']):
                c.execute('''
                    INSERT INTO steps (recipe_id, step_order, description)
                    VALUES (?, ?, ?)
                ''', (recipe_id, idx + 1, step))

        update_fts(conn, recipe_id)

        conn.commit()
        conn.close()
        self._send_json({'message': 'Recipe updated'})

    def _update_shopping_item(self, item_id):
        data = self._read_body()
        conn = get_conn()
        c = conn.cursor()

        existing = c.execute('SELECT * FROM shopping_list WHERE id = ?', (item_id,)).fetchone()
        if not existing:
            conn.close()
            self._send_json({'error': 'Item not found'}, 404)
            return

        if 'checked' in data:
            c.execute(
                'UPDATE shopping_list SET checked = ? WHERE id = ?',
                (1 if data['checked'] else 0, item_id)
            )

        if 'ingredient_name' in data or 'amount' in data or 'unit' in data:
            new_name = data.get('ingredient_name', existing['ingredient_name']).strip() if 'ingredient_name' in data else existing['ingredient_name']
            new_unit = data.get('unit', existing['unit']).strip() if 'unit' in data else existing['unit']
            c.execute('''
                UPDATE shopping_list SET ingredient_name = ?, amount = ?, unit = ?
                WHERE id = ?
            ''', (
                new_name,
                float(data.get('amount', existing['amount'])),
                new_unit,
                item_id
            ))

        conn.commit()
        conn.close()
        self._send_json({'message': 'Item updated'})

    def _toggle_all_items(self):
        data = self._read_body()
        checked = 1 if data.get('checked', False) else 0
        conn = get_conn()
        conn.execute('UPDATE shopping_list SET checked = ?', (checked,))
        conn.commit()
        conn.close()
        self._send_json({'message': 'All items updated'})

    def do_DELETE(self):
        path = urllib.parse.urlparse(self.path).path

        try:
            if path.startswith('/api/recipes/'):
                recipe_id = int(path.split('/')[-1])
                self._delete_recipe(recipe_id)
            elif path.startswith('/api/shopping-list/'):
                item_id = int(path.split('/')[-1])
                self._delete_shopping_item(item_id)
            else:
                self._send_json({'error': 'Not found'}, 404)
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
            self._send_json({'error': str(e)}, 500)

    def _delete_recipe(self, recipe_id):
        conn = get_conn()
        existing = conn.execute('SELECT * FROM recipes WHERE id = ?', (recipe_id,)).fetchone()
        if not existing:
            conn.close()
            self._send_json({'error': 'Recipe not found'}, 404)
            return

        update_fts(conn, recipe_id, delete=True)
        conn.execute('DELETE FROM recipes WHERE id = ?', (recipe_id,))
        conn.commit()
        conn.close()
        self._send_json({'message': 'Recipe deleted'})

    def _delete_shopping_item(self, item_id):
        conn = get_conn()
        existing = conn.execute('SELECT * FROM shopping_list WHERE id = ?', (item_id,)).fetchone()
        if not existing:
            conn.close()
            self._send_json({'error': 'Item not found'}, 404)
            return

        conn.execute('DELETE FROM shopping_list WHERE id = ?', (item_id,))
        conn.commit()
        conn.close()
        self._send_json({'message': 'Item deleted'})

    def log_message(self, format, *args):
        pass


def main():
    init_db()
    port = int(os.environ.get('PORT', 8000))
    server = HTTPServer(('0.0.0.0', port), RecipeHandler)
    print(f'Server running on http://localhost:{port}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nShutting down...')
        server.server_close()


if __name__ == '__main__':
    main()
