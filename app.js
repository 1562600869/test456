const API_BASE = '/api';
let currentRecipe = null;
let currentServingsScale = 1;
let editingRecipeId = null;
let isMergeMode = false;
let selectedMergeItems = [];

function parseAmount(amountStr) {
    if (!amountStr) return null;
    const s = String(amountStr).trim();
    const match = s.match(/^([\d.]+)/);
    if (match) {
        const num = parseFloat(match[1]);
        if (!isNaN(num)) return num;
    }
    return null;
}

function formatScaledAmount(ing, scale) {
    if (ing.amount_value === null || ing.amount_value === undefined) {
        return ing.amount_str || ing.amount;
    }
    const scaled = ing.amount_value * scale;
    const displayAmount = scaled === parseInt(scaled) ? parseInt(scaled) : scaled.toFixed(1);
    const match = String(ing.amount_str || ing.amount).match(/^([\d.]+)(.*)/);
    if (match && match[2]) {
        return `${displayAmount}${match[2].trim()}`;
    }
    return `${displayAmount} ${ing.unit}`;
}

document.addEventListener('DOMContentLoaded', () => {
    initTabs();
    initForm();
    loadRecipes();
    loadCategories();
    loadShoppingList();
    initSearch();
});

function showToast(message, type = 'success') {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => toast.classList.add('show'), 10);
    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => toast.remove(), 300);
    }, 2500);
}

async function apiRequest(url, method = 'GET', data = null) {
    const options = {
        method,
        headers: { 'Content-Type': 'application/json' }
    };
    if (data) options.body = JSON.stringify(data);
    try {
        const res = await fetch(API_BASE + url, options);
        const json = await res.json();
        if (!res.ok) throw new Error(json.error || '请求失败');
        return json;
    } catch (err) {
        showToast(err.message, 'error');
        throw err;
    }
}

function initTabs() {
    const tabs = document.querySelectorAll('.tab-btn');
    tabs.forEach(tab => {
        tab.addEventListener('click', () => {
            tabs.forEach(t => t.classList.remove('active'));
            tab.classList.add('active');
            const tabId = tab.dataset.tab;
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            document.getElementById(tabId).classList.add('active');
            if (tabId === 'shopping') {
                loadShoppingList();
            }
        });
    });
}

function initSearch() {
    const searchBtn = document.getElementById('search-btn');
    const searchInput = document.getElementById('search-input');
    const categoryFilter = document.getElementById('category-filter');

    const doSearch = () => {
        const search = searchInput.value.trim();
        const category = categoryFilter.value;
        loadRecipes(search, category);
    };

    searchBtn.addEventListener('click', doSearch);
    searchInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') doSearch();
    });
    categoryFilter.addEventListener('change', doSearch);
}

async function loadRecipes(search = '', category = '') {
    const list = document.getElementById('recipe-list');
    list.innerHTML = '<p style="text-align:center;color:#999;padding:40px;">加载中...</p>';

    let url = '/recipes';
    const params = [];
    if (search) params.push(`search=${encodeURIComponent(search)}`);
    if (category) params.push(`category=${encodeURIComponent(category)}`);
    if (params.length) url += '?' + params.join('&');

    try {
        const recipes = await apiRequest(url);
        renderRecipes(recipes);
    } catch (e) {
        list.innerHTML = '<p style="text-align:center;color:#999;padding:40px;">加载失败</p>';
    }
}

function renderRecipes(recipes) {
    const list = document.getElementById('recipe-list');
    if (!recipes.length) {
        list.innerHTML = `
            <div class="empty-state">
                <p style="font-size:48px;">🍽️</p>
                <p>暂无食谱，快去添加一个吧！</p>
            </div>
        `;
        return;
    }

    list.innerHTML = recipes.map(recipe => {
        const ingredientsPreview = recipe.ingredients.map(i => i.name).join('、');
        const caloriesHtml = recipe.total_calories !== null && recipe.total_calories !== undefined
            ? `<div class="calories">🔥 约 ${recipe.calories_per_serving} 千卡/份</div>`
            : `<div class="calories" style="color:#999;">🔥 热量: —</div>`;
        return `
            <div class="recipe-card" onclick="showRecipeDetail(${recipe.id})">
                ${recipe.image_url
                    ? `<img src="${recipe.image_url}" alt="${recipe.name}" onerror="this.style.background='linear-gradient(135deg, #a8edea 0%, #fed6e3 100%)'">`
                    : '<img alt="' + recipe.name + '">'}
                <div class="card-body">
                    <h3>${recipe.name}</h3>
                    <div class="meta">
                        <span>📂 ${recipe.category}</span>
                        <span class="difficulty ${recipe.difficulty}">${recipe.difficulty}</span>
                        <span>⏱️ ${recipe.time}分钟</span>
                        <span>👥 ${recipe.servings}人份</span>
                    </div>
                    <div class="ingredients-preview">${ingredientsPreview || '暂无食材'}</div>
                    ${caloriesHtml}
                </div>
            </div>
        `;
    }).join('');
}

async function loadCategories() {
    try {
        const categories = await apiRequest('/categories');
        const select = document.getElementById('category-filter');
        const currentValue = select.value;
        select.innerHTML = '<option value="">全部分类</option>' +
            categories.map(c => `<option value="${c}">${c}</option>`).join('');
        select.value = currentValue;
    } catch (e) {}
}

function initForm() {
    addIngredientRow();
    addStepRow();
    document.getElementById('recipe-form').addEventListener('submit', handleRecipeSubmit);
}

function addIngredientRow() {
    const container = document.getElementById('ingredients-container');
    const row = document.createElement('div');
    row.className = 'ingredient-row';
    row.innerHTML = `
        <input type="text" name="ingredient-name" placeholder="食材名称" required>
        <input type="text" name="ingredient-amount" placeholder="用量(如:300, 适量, 少许)" required>
        <select name="ingredient-unit" required>
            <option value="g">g</option>
            <option value="kg">kg</option>
            <option value="ml">ml</option>
            <option value="个">个</option>
            <option value="只">只</option>
            <option value="勺">勺</option>
            <option value="汤匙">汤匙</option>
            <option value="杯">杯</option>
            <option value="把">把</option>
            <option value="颗">颗</option>
        </select>
        <input type="number" name="ingredient-calories" placeholder="每100g热量(可选)" step="0.1" min="0">
        <button type="button" class="remove-btn" onclick="this.parentElement.remove()">×</button>
    `;
    container.appendChild(row);
}

function addStepRow() {
    const container = document.getElementById('steps-container');
    const row = document.createElement('div');
    row.className = 'step-row';
    const stepNum = container.children.length + 1;
    row.innerHTML = `
        <span class="step-number">${stepNum}</span>
        <input type="text" name="step-description" placeholder="步骤描述" required>
        <button type="button" class="remove-btn" onclick="removeStepRow(this)">×</button>
    `;
    container.appendChild(row);
}

function removeStepRow(btn) {
    const container = document.getElementById('steps-container');
    if (container.children.length <= 1) return;
    btn.parentElement.remove();
    updateStepNumbers();
}

function updateStepNumbers() {
    document.querySelectorAll('.step-row .step-number').forEach((num, idx) => {
        num.textContent = idx + 1;
    });
}

function resetForm() {
    document.getElementById('recipe-form').reset();
    document.getElementById('ingredients-container').innerHTML = '';
    document.getElementById('steps-container').innerHTML = '';
    addIngredientRow();
    addStepRow();
    editingRecipeId = null;
    document.querySelector('#add-recipe h2').textContent = '添加新食谱';
}

async function handleRecipeSubmit(e) {
    e.preventDefault();
    const form = e.target;
    const formData = new FormData(form);

    const ingredients = [];
    document.querySelectorAll('.ingredient-row').forEach(row => {
        const name = row.querySelector('[name="ingredient-name"]').value.trim();
        const amount = row.querySelector('[name="ingredient-amount"]').value.trim();
        const unit = row.querySelector('[name="ingredient-unit"]').value;
        const calories = row.querySelector('[name="ingredient-calories"]').value;
        if (name && amount) {
            ingredients.push({
                name,
                amount: amount,
                unit,
                calories_per_100g: calories ? parseFloat(calories) : null
            });
        }
    });

    const steps = [];
    document.querySelectorAll('.step-row').forEach(row => {
        const desc = row.querySelector('[name="step-description"]').value.trim();
        if (desc) steps.push(desc);
    });

    if (!ingredients.length) {
        showToast('请至少添加一个食材', 'error');
        return;
    }
    if (!steps.length) {
        showToast('请至少添加一个步骤', 'error');
        return;
    }

    const recipeData = {
        name: formData.get('name').trim(),
        category: formData.get('category').trim(),
        difficulty: formData.get('difficulty'),
        time: parseInt(formData.get('time')),
        servings: parseInt(formData.get('servings')),
        image_url: formData.get('image_url').trim(),
        ingredients,
        steps
    };

    try {
        if (editingRecipeId) {
            await apiRequest(`/recipes/${editingRecipeId}`, 'PUT', recipeData);
            showToast('食谱更新成功！');
        } else {
            await apiRequest('/recipes', 'POST', recipeData);
            showToast('食谱添加成功！');
        }
        resetForm();
        loadRecipes();
        loadCategories();
        document.querySelector('[data-tab="recipes"]').click();
    } catch (e) {}
}

async function showRecipeDetail(id) {
    try {
        const recipe = await apiRequest(`/recipes/${id}`);
        currentRecipe = recipe;
        currentServingsScale = 1;
        renderRecipeDetail(recipe);
        document.getElementById('recipe-modal').classList.add('show');
    } catch (e) {}
}

function renderRecipeDetail(recipe) {
    const modalBody = document.getElementById('modal-body');
    const scale = currentServingsScale;

    const ingredientsHtml = recipe.ingredients.map(ing => {
        const displayAmount = formatScaledAmount(ing, scale);
        let caloriesHtml = '';
        if (ing.calories_per_100g && (ing.unit === 'g' || ing.unit === 'ml')) {
            caloriesHtml = `<span class="ing-calories">(${ing.calories_per_100g} kcal/100g)</span>`;
        } else if (ing.calories_per_100g) {
            caloriesHtml = `<span class="ing-calories" style="color:#999;">(热量: —)</span>`;
        }
        return `
            <li>
                <span class="ing-name">${ing.name} ${caloriesHtml}</span>
                <span class="ing-amount">${displayAmount}</span>
            </li>
        `;
    }).join('');

    const stepsHtml = recipe.steps.map(step => `
        <li>${step.description}</li>
    `).join('');

    const caloriesHtml = recipe.total_calories !== null && recipe.total_calories !== undefined
        ? `
            <div class="calories-info">
                <p>🔥 总热量：约 ${(recipe.total_calories * scale).toFixed(1)} 千卡</p>
                <p>📊 每份热量：约 ${(recipe.calories_per_serving * scale).toFixed(1)} 千卡</p>
            </div>
        `
        : `
            <div class="calories-info" style="background:linear-gradient(135deg, #f5f5f5 0%, #e8e8e8 100%);">
                <p style="color:#666;">🔥 总热量：—</p>
                <p style="color:#666;">📊 每份热量：—</p>
            </div>
        `;

    const scaledServings = Math.round(recipe.servings * scale);

    modalBody.innerHTML = `
        <div class="recipe-detail">
            <h2>${recipe.name}</h2>
            ${recipe.image_url
                ? `<img src="${recipe.image_url}" alt="${recipe.name}" onerror="this.style.background='linear-gradient(135deg, #a8edea 0%, #fed6e3 100%)'">`
                : '<img alt="' + recipe.name + '">'}
            
            <div class="meta-info">
                <div>📂 ${recipe.category}</div>
                <div class="difficulty ${recipe.difficulty}">${recipe.difficulty}</div>
                <div>⏱️ ${recipe.time} 分钟</div>
                <div>👥 原食谱 ${recipe.servings} 人份</div>
            </div>

            ${caloriesHtml}

            <div class="serving-selector">
                <label>调整份数：</label>
                <input type="number" id="servings-input" value="${scaledServings}" min="1" step="1">
                <span>人份</span>
                <span style="color:#667eea;margin-left:10px;">
                    (×${scale.toFixed(2)})
                </span>
            </div>

            <h3>📝 食材清单</h3>
            <ul class="ingredient-list" id="scaled-ingredients">
                ${ingredientsHtml}
            </ul>

            <h3>👨‍🍳 烹饪步骤</h3>
            <ol class="step-list">
                ${stepsHtml}
            </ol>

            <div class="modal-actions">
                <button class="add-to-shopping-btn" onclick="addToShoppingList()">🛒 添加到购物清单</button>
                <button class="edit-btn" onclick="editRecipe(${recipe.id})">✏️ 编辑</button>
                <button class="delete-btn" onclick="deleteRecipe(${recipe.id})">🗑️ 删除</button>
            </div>
        </div>
    `;

    document.getElementById('servings-input').addEventListener('change', (e) => {
        const newServings = parseInt(e.target.value) || 1;
        currentServingsScale = newServings / recipe.servings;
        updateScaledIngredients(recipe);
    });
}

function updateScaledIngredients(recipe) {
    const scale = currentServingsScale;
    const list = document.getElementById('scaled-ingredients');
    list.innerHTML = recipe.ingredients.map(ing => {
        const displayAmount = formatScaledAmount(ing, scale);
        let caloriesHtml = '';
        if (ing.calories_per_100g && (ing.unit === 'g' || ing.unit === 'ml')) {
            caloriesHtml = `<span class="ing-calories">(${ing.calories_per_100g} kcal/100g)</span>`;
        } else if (ing.calories_per_100g) {
            caloriesHtml = `<span class="ing-calories" style="color:#999;">(热量: —)</span>`;
        }
        return `
            <li>
                <span class="ing-name">${ing.name} ${caloriesHtml}</span>
                <span class="ing-amount">${displayAmount}</span>
            </li>
        `;
    }).join('');

    const scaleDisplay = document.querySelector('.serving-selector span:nth-child(4)');
    if (scaleDisplay) {
        scaleDisplay.textContent = `(×${scale.toFixed(2)})`;
    }

    if (recipe.total_calories !== null && recipe.total_calories !== undefined) {
        const caloriesInfo = document.querySelector('.calories-info');
        if (caloriesInfo) {
            caloriesInfo.innerHTML = `
                <p>🔥 总热量：约 ${(recipe.total_calories * scale).toFixed(1)} 千卡</p>
                <p>📊 每份热量：约 ${(recipe.calories_per_serving * scale).toFixed(1)} 千卡</p>
            `;
        }
    }
}

async function addToShoppingList() {
    if (!currentRecipe) return;

    const scale = currentServingsScale;
    const items = currentRecipe.ingredients.map(ing => ({
        name: ing.name,
        amount: ing.amount_str || ing.amount,
        unit: ing.unit
    }));

    const numericItems = items.filter(item => parseAmount(item.amount) !== null);
    if (numericItems.length === 0) {
        showToast('没有可量化的食材可以添加', 'error');
        return;
    }

    try {
        await apiRequest('/shopping-list/add', 'POST', {
            items: numericItems,
            recipe_name: currentRecipe.name,
            servings_scale: scale
        });
        showToast(`已添加 ${numericItems.length} 项食材到购物清单！`);
        closeModal();
    } catch (e) {}
}

async function editRecipe(id) {
    try {
        const recipe = await apiRequest(`/recipes/${id}`);
        editingRecipeId = id;

        const form = document.getElementById('recipe-form');
        form.name.value = recipe.name;
        form.category.value = recipe.category;
        form.difficulty.value = recipe.difficulty;
        form.time.value = recipe.time;
        form.servings.value = recipe.servings;
        form.image_url.value = recipe.image_url || '';

        document.getElementById('ingredients-container').innerHTML = '';
        recipe.ingredients.forEach(ing => {
            const row = document.createElement('div');
            row.className = 'ingredient-row';
            const amountValue = ing.amount_str !== undefined ? ing.amount_str : ing.amount;
            row.innerHTML = `
                <input type="text" name="ingredient-name" value="${ing.name}" required>
                <input type="text" name="ingredient-amount" value="${amountValue}" required>
                <select name="ingredient-unit" required>
                    <option value="g" ${ing.unit === 'g' ? 'selected' : ''}>g</option>
                    <option value="kg" ${ing.unit === 'kg' ? 'selected' : ''}>kg</option>
                    <option value="ml" ${ing.unit === 'ml' ? 'selected' : ''}>ml</option>
                    <option value="个" ${ing.unit === '个' ? 'selected' : ''}>个</option>
                    <option value="只" ${ing.unit === '只' ? 'selected' : ''}>只</option>
                    <option value="勺" ${ing.unit === '勺' ? 'selected' : ''}>勺</option>
                    <option value="汤匙" ${ing.unit === '汤匙' ? 'selected' : ''}>汤匙</option>
                    <option value="杯" ${ing.unit === '杯' ? 'selected' : ''}>杯</option>
                    <option value="把" ${ing.unit === '把' ? 'selected' : ''}>把</option>
                    <option value="颗" ${ing.unit === '颗' ? 'selected' : ''}>颗</option>
                </select>
                <input type="number" name="ingredient-calories" value="${ing.calories_per_100g || ''}" placeholder="每100g热量(可选)" step="0.1" min="0">
                <button type="button" class="remove-btn" onclick="this.parentElement.remove()">×</button>
            `;
            document.getElementById('ingredients-container').appendChild(row);
        });

        document.getElementById('steps-container').innerHTML = '';
        recipe.steps.forEach(step => {
            const row = document.createElement('div');
            row.className = 'step-row';
            const stepNum = document.getElementById('steps-container').children.length + 1;
            row.innerHTML = `
                <span class="step-number">${stepNum}</span>
                <input type="text" name="step-description" value="${step.description}" required>
                <button type="button" class="remove-btn" onclick="removeStepRow(this)">×</button>
            `;
            document.getElementById('steps-container').appendChild(row);
        });

        document.querySelector('#add-recipe h2').textContent = '编辑食谱';
        closeModal();
        document.querySelector('[data-tab="add-recipe"]').click();
    } catch (e) {}
}

async function deleteRecipe(id) {
    if (!confirm('确定要删除这个食谱吗？')) return;
    try {
        await apiRequest(`/recipes/${id}`, 'DELETE');
        showToast('食谱已删除');
        closeModal();
        loadRecipes();
        loadCategories();
    } catch (e) {}
}

function closeModal() {
    document.getElementById('recipe-modal').classList.remove('show');
    currentRecipe = null;
    currentServingsScale = 1;
}

document.querySelector('.modal').addEventListener('click', (e) => {
    if (e.target.classList.contains('modal')) closeModal();
});

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeModal();
});

async function loadShoppingList() {
    try {
        const items = await apiRequest('/shopping-list');
        renderShoppingList(items);
    } catch (e) {}
}

function renderShoppingList(items) {
    const list = document.getElementById('shopping-list');
    if (!items.length) {
        list.innerHTML = `
            <div class="empty-state">
                <p style="font-size:48px;">🛒</p>
                <p>购物清单是空的</p>
                <p style="font-size:14px;margin-top:5px;">从食谱中添加食材，或者手动添加</p>
            </div>
        `;
        return;
    }

    list.innerHTML = items.map(item => {
        const amount = item.amount === parseInt(item.amount)
            ? parseInt(item.amount)
            : item.amount.toFixed(1);
        const sourceHtml = item.source_recipes && item.source_recipes.length
            ? `<span class="item-source">(${item.source_recipes.join(', ')})</span>`
            : '';
        const isSelected = selectedMergeItems.includes(item.id);
        const checkboxHtml = isMergeMode
            ? `<input type="checkbox" ${isSelected ? 'checked' : ''} onchange="toggleMergeSelect(${item.id}, this.checked)" style="accent-color:#11998e;">`
            : `<input type="checkbox" ${item.checked ? 'checked' : ''} onchange="toggleItem(${item.id}, this.checked)">`;
        const itemClass = isMergeMode
            ? `shopping-item ${isSelected ? 'checked' : ''}`
            : `shopping-item ${item.checked ? 'checked' : ''}`;
        const actionsHtml = isMergeMode ? '' : `
            <div class="item-actions">
                <button class="edit-btn" onclick="editShoppingItem(${item.id})">编辑</button>
                <button class="delete-btn" onclick="deleteShoppingItem(${item.id})">删除</button>
            </div>
        `;
        return `
            <div class="${itemClass}" data-id="${item.id}">
                ${checkboxHtml}
                <span class="item-name">${item.ingredient_name}</span>
                ${sourceHtml}
                <span class="item-amount">${amount} ${item.unit}</span>
                ${actionsHtml}
            </div>
        `;
    }).join('');

    updateMergeButtons();
}

async function toggleItem(id, checked) {
    try {
        await apiRequest(`/shopping-list/${id}`, 'PUT', { checked });
        const item = document.querySelector(`.shopping-item[data-id="${id}"]`);
        if (item) {
            item.classList.toggle('checked', checked);
        }
    } catch (e) {}
}

function toggleMergeMode() {
    isMergeMode = true;
    selectedMergeItems = [];
    loadShoppingList();
}

function cancelMergeMode() {
    isMergeMode = false;
    selectedMergeItems = [];
    loadShoppingList();
}

function toggleMergeSelect(id, checked) {
    if (checked) {
        if (!selectedMergeItems.includes(id)) {
            selectedMergeItems.push(id);
        }
    } else {
        selectedMergeItems = selectedMergeItems.filter(i => i !== id);
    }
    const item = document.querySelector(`.shopping-item[data-id="${id}"]`);
    if (item) {
        item.classList.toggle('checked', checked);
    }
    updateMergeButtons();
}

function updateMergeButtons() {
    const mergeModeBtn = document.getElementById('merge-mode-btn');
    const mergeBtn = document.getElementById('merge-btn');
    const cancelMergeBtn = document.getElementById('cancel-merge-btn');

    if (isMergeMode) {
        mergeModeBtn.style.display = 'none';
        mergeBtn.style.display = selectedMergeItems.length >= 2 ? 'inline-block' : 'none';
        cancelMergeBtn.style.display = 'inline-block';
        if (mergeBtn) {
            mergeBtn.textContent = `合并选中 (${selectedMergeItems.length})`;
        }
    } else {
        mergeModeBtn.style.display = 'inline-block';
        mergeBtn.style.display = 'none';
        cancelMergeBtn.style.display = 'none';
    }
}

async function mergeSelectedItems() {
    if (selectedMergeItems.length < 2) {
        showToast('请选择至少2条记录进行合并', 'error');
        return;
    }
    try {
        await apiRequest('/shopping-list/merge', 'POST', { item_ids: selectedMergeItems });
        showToast('合并成功！');
        isMergeMode = false;
        selectedMergeItems = [];
        loadShoppingList();
    } catch (e) {}
}

async function toggleAllItems(checked) {
    try {
        await apiRequest('/shopping-list/toggle-all', 'PUT', { checked });
        loadShoppingList();
    } catch (e) {}
}

async function editShoppingItem(id) {
    const item = document.querySelector(`.shopping-item[data-id="${id}"]`);
    if (!item) return;

    const nameSpan = item.querySelector('.item-name');
    const amountSpan = item.querySelector('.item-amount');

    const currentName = nameSpan.textContent;
    const currentText = amountSpan.textContent;
    const [currentAmount, currentUnit] = currentText.split(' ');

    const newName = prompt('食材名称：', currentName);
    if (newName === null) return;

    const newAmountStr = prompt('数量：', currentAmount);
    if (newAmountStr === null) return;
    const newAmount = parseFloat(newAmountStr);
    if (isNaN(newAmount) || newAmount <= 0) {
        showToast('请输入有效的数量', 'error');
        return;
    }

    const newUnit = prompt('单位：', currentUnit);
    if (newUnit === null) return;

    try {
        await apiRequest(`/shopping-list/${id}`, 'PUT', {
            ingredient_name: newName.trim(),
            amount: newAmount,
            unit: newUnit.trim()
        });
        showToast('已更新');
        loadShoppingList();
    } catch (e) {}
}

async function deleteShoppingItem(id) {
    if (!confirm('确定删除这个食材吗？')) return;
    try {
        await apiRequest(`/shopping-list/${id}`, 'DELETE');
        showToast('已删除');
        loadShoppingList();
    } catch (e) {}
}

async function addManualItem() {
    const name = document.getElementById('manual-name').value.trim();
    const amountStr = document.getElementById('manual-amount').value;
    const unit = document.getElementById('manual-unit').value;

    if (!name || !amountStr) {
        showToast('请填写食材名称和数量', 'error');
        return;
    }

    const amount = parseFloat(amountStr);
    if (isNaN(amount) || amount <= 0) {
        showToast('请输入有效的数量', 'error');
        return;
    }

    try {
        await apiRequest('/shopping-list', 'POST', {
            ingredient_name: name,
            amount,
            unit
        });
        showToast('已添加');
        document.getElementById('manual-name').value = '';
        document.getElementById('manual-amount').value = '';
        loadShoppingList();
    } catch (e) {}
}

async function clearShoppingList() {
    if (!confirm('确定清空整个购物清单吗？')) return;
    try {
        await apiRequest('/shopping-list/clear', 'POST');
        showToast('已清空');
        loadShoppingList();
    } catch (e) {}
}

async function exportShoppingList() {
    try {
        const res = await fetch(API_BASE + '/shopping-list/export');
        const text = await res.text();
        const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `购物清单_${new Date().toLocaleDateString('zh-CN')}.txt`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        showToast('已导出');
    } catch (e) {}
}
