## 1. 架构设计

```mermaid
flowchart TD
    A["浏览器前端<br/>（原生JS/CSS/HTML）"] --> B["HTTP请求<br/>（GET/POST/PUT/DELETE）"]
    B --> C["Python HTTP服务器<br/>（http.server 标准库）"]
    C --> D["请求路由分发"]
    D --> E["API处理器"]
    E --> F["SQLite数据库<br/>（sqlite3 标准库）"]
    F --> G["FTS5全文搜索索引"]
    F --> H["数据持久化存储"]
```

## 2. 技术描述

- **前端**：原生 JavaScript (ES6+) + CSS3 + HTML5，无任何框架依赖
- **后端**：Python 3 标准库（http.server, sqlite3, json, urllib.parse, os），不安装任何第三方包
- **数据库**：SQLite 3（Python内置），使用 FTS5 扩展实现全文搜索
- **数据交换**：JSON 格式
- **静态资源**：由 Python 服务器直接提供

## 3. 服务目录结构

```
/
├── server.py              # 主服务器入口，路由分发
├── database.py            # 数据库操作封装
├── init_db.py             # 数据库初始化脚本
├── static/
│   ├── index.html         # 主页面
│   ├── css/
│   │   └── style.css      # 样式文件
│   └── js/
│       └── app.js         # 前端主逻辑
└── data/
    └── recipes.db         # SQLite数据库文件（运行时创建）
```

## 4. API 定义

### 4.1 食谱相关 API

```javascript
// 数据类型定义
interface Ingredient {
  id?: number;
  name: string;
  quantity: number;
  unit: string;
  calories_per_100g?: number;
}

interface Recipe {
  id?: number;
  name: string;
  category: string;
  difficulty: 'easy' | 'medium' | 'hard';
  cook_time: number;       // 分钟
  servings: number;        // 几人份
  image_url: string;
  ingredients: Ingredient[];
  steps: string[];
  created_at?: string;
  updated_at?: string;
}

interface ShoppingItem {
  id?: number;
  name: string;
  quantity: number;
  unit: string;
  checked: boolean;
  source_recipes: string[];  // 来源食谱名称列表
}
```

| Method | Path | Purpose | Request Body | Response |
|--------|------|---------|--------------|----------|
| GET | `/api/recipes` | 获取食谱列表，支持搜索和筛选 | Query: `?search=xxx&category=xxx` | `{ recipes: Recipe[] }` |
| GET | `/api/recipes/:id` | 获取单个食谱详情 | - | `Recipe` |
| POST | `/api/recipes` | 创建新食谱 | `Recipe` | `{ id: number, ...Recipe }` |
| PUT | `/api/recipes/:id` | 更新食谱 | `Recipe` | `Recipe` |
| DELETE | `/api/recipes/:id` | 删除食谱 | - | `{ success: true }` |
| GET | `/api/categories` | 获取所有分类 | - | `{ categories: string[] }` |

### 4.2 购物清单相关 API

| Method | Path | Purpose | Request Body | Response |
|--------|------|---------|--------------|----------|
| GET | `/api/shopping` | 获取购物清单 | - | `{ items: ShoppingItem[] }` |
| POST | `/api/shopping/add` | 从食谱添加食材到清单 | `{ recipe_id: number, servings: number }` | `{ items: ShoppingItem[] }` |
| POST | `/api/shopping` | 手动添加食材 | `{ name, quantity, unit }` | `ShoppingItem` |
| PUT | `/api/shopping/:id` | 更新购物项（勾选/修改数量） | `{ checked?, quantity? }` | `ShoppingItem` |
| DELETE | `/api/shopping/:id` | 删除购物项 | - | `{ success: true }` |
| DELETE | `/api/shopping/clear` | 清空购物清单 | - | `{ success: true }` |
| GET | `/api/shopping/export` | 导出为文本 | - | `text/plain` 格式 |

## 5. 服务端架构

```mermaid
flowchart LR
    A["server.py<br/>HTTPServer + RequestHandler"] --> B["路由分发"]
    B --> C["static_handler<br/>处理静态文件"]
    B --> D["api_handler<br/>处理API请求"]
    D --> E["database.py<br/>DB操作封装"]
    E --> F["SQLite<br/>recipes 表"]
    E --> G["SQLite<br/>ingredients 表"]
    E --> H["SQLite<br/>shopping_items 表"]
    E --> I["FTS5<br/>recipes_fts 索引"]
```

### 模块职责

- **server.py**: HTTP服务器，请求解析，路由分发，响应格式化
- **database.py**: 所有数据库操作，SQL封装，事务处理，FTS5索引维护

## 6. 数据模型

### 6.1 ER 图

```mermaid
erDiagram
    RECIPES ||--o{ INGREDIENTS : contains
    RECIPES {
        INTEGER id PK
        TEXT name
        TEXT category
        TEXT difficulty
        INTEGER cook_time
        INTEGER servings
        TEXT image_url
        TEXT steps
        DATETIME created_at
        DATETIME updated_at
    }
    INGREDIENTS {
        INTEGER id PK
        INTEGER recipe_id FK
        TEXT name
        REAL quantity
        TEXT unit
        REAL calories_per_100g
    }
    SHOPPING_ITEMS {
        INTEGER id PK
        TEXT name
        REAL quantity
        TEXT unit
        BOOLEAN checked
        TEXT source_recipes
    }
```

### 6.2 DDL 语句

```sql
-- 食谱表
CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
    cook_time INTEGER NOT NULL,
    servings INTEGER NOT NULL,
    image_url TEXT,
    steps TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 食材表
CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    calories_per_100g REAL,
    FOREIGN KEY (recipe_id) REFERENCES recipes (id) ON DELETE CASCADE
);

-- 购物清单表
CREATE TABLE IF NOT EXISTS shopping_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    checked BOOLEAN DEFAULT 0,
    source_recipes TEXT DEFAULT '[]'
);

-- FTS5 全文搜索索引
CREATE VIRTUAL TABLE IF NOT EXISTS recipes_fts USING fts5(
    name,
    ingredients,
    steps,
    content='recipes',
    content_rowid='id'
);

-- 触发器维护 FTS 索引
CREATE TRIGGER IF NOT EXISTS recipes_after_insert AFTER INSERT ON recipes BEGIN
    INSERT INTO recipes_fts(rowid, name, ingredients, steps)
    VALUES (
        new.id,
        new.name,
        (SELECT GROUP_CONCAT(name, ' ') FROM ingredients WHERE recipe_id = new.id),
        new.steps
    );
END;

CREATE TRIGGER IF NOT EXISTS recipes_after_update AFTER UPDATE ON recipes BEGIN
    UPDATE recipes_fts SET
        name = new.name,
        ingredients = (SELECT GROUP_CONCAT(name, ' ') FROM ingredients WHERE recipe_id = new.id),
        steps = new.steps
    WHERE rowid = new.id;
END;

CREATE TRIGGER IF NOT EXISTS recipes_after_delete AFTER DELETE ON recipes BEGIN
    DELETE FROM recipes_fts WHERE rowid = old.id;
END;

CREATE TRIGGER IF NOT EXISTS ingredients_after_insert AFTER INSERT ON ingredients BEGIN
    UPDATE recipes_fts SET
        ingredients = (SELECT GROUP_CONCAT(name, ' ') FROM ingredients WHERE recipe_id = new.recipe_id)
    WHERE rowid = new.recipe_id;
END;

CREATE TRIGGER IF NOT EXISTS ingredients_after_update AFTER UPDATE ON ingredients BEGIN
    UPDATE recipes_fts SET
        ingredients = (SELECT GROUP_CONCAT(name, ' ') FROM ingredients WHERE recipe_id = new.recipe_id)
    WHERE rowid = new.recipe_id;
END;

CREATE TRIGGER IF NOT EXISTS ingredients_after_delete AFTER DELETE ON ingredients BEGIN
    UPDATE recipes_fts SET
        ingredients = (SELECT GROUP_CONCAT(name, ' ') FROM ingredients WHERE recipe_id = old.recipe_id)
    WHERE rowid = old.recipe_id;
END;
```

### 6.3 初始示例数据

```sql
-- 示例食谱数据
INSERT INTO recipes (name, category, difficulty, cook_time, servings, image_url, steps) VALUES
('番茄炒蛋', '家常菜', 'easy', 15, 2, 'https://images.unsplash.com/photo-1546069901-ba9599a7e63c?w=400',
 '["1. 番茄切块，鸡蛋打散","2. 热锅下油，炒鸡蛋盛出","3. 炒番茄至出汁","4. 加入鸡蛋翻炒均匀","5. 加盐调味出锅"]');

INSERT INTO ingredients (recipe_id, name, quantity, unit, calories_per_100g) VALUES
(1, '番茄', 200, 'g', 18),
(1, '鸡蛋', 100, 'g', 155),
(1, '食用油', 15, 'g', 899),
(1, '盐', 3, 'g', 0);

INSERT INTO recipes (name, category, difficulty, cook_time, servings, image_url, steps) VALUES
('红烧肉', '家常菜', 'medium', 90, 4, 'https://images.unsplash.com/photo-1544025162-d76694265947?w=400',
 '["1. 五花肉切块焯水","2. 炒糖色至琥珀色","3. 加入肉块翻炒上色","4. 加料酒、生抽、老抽","5. 加水炖45分钟","6. 大火收汁"]');

INSERT INTO ingredients (recipe_id, name, quantity, unit, calories_per_100g) VALUES
(2, '五花肉', 500, 'g', 395),
(2, '冰糖', 30, 'g', 380),
(2, '生抽', 20, 'g', 20),
(2, '老抽', 10, 'g', 50),
(2, '料酒', 30, 'g', 100);
```
