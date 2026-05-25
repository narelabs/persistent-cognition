# UX-to-AST Mapping Guide

Link user-visible UI components to their code locations for instant navigation.

## Why UX Mapping?

**Problem:** User reports "Login button doesn't work"  
**Traditional:** Spend 15 minutes grepping for the code  
**With UX Mapping:** Find it in 0.3 seconds

## Quick Start

### 1. Register a Component

```python
from persistent_cognition.ux_mapping import UXMapping
from persistent_cognition import DynamicSegmentedMemory

memory = DynamicSegmentedMemory(".memory/project.json")
mapper = UXMapping(memory)

mapper.register_component(
    file_path="src/components/LoginButton.tsx",
    component_name="LoginButton",
    user_description_en="Blue login button in top right corner",
    component_type="button"
)
```

### 2. Find by Description

```python
results = mapper.find_component("login button")

for result in results:
    print(f"File: {result['file_path']}")
    print(f"Lines: {result['line_start']}-{result['line_end']}")
```

## Component Types

- `button` - Buttons
- `form` - Forms
- `input` - Input fields
- `modal` - Modal dialogs
- `page` - Pages
- `menu` - Menus
- `card` - Cards
- `list` - Lists
- `table` - Tables

## Best Practices

### 1. Register as You Build

Register components when you create them.

### 2. Use Clear Descriptions

**Good:** "Red delete button in user table actions column"  
**Bad:** "Button"

### 3. Include Context

Describe what it is, where it is, what it does.

### 4. Bilingual Support

```python
mapper.register_component(
    file_path="src/components/SubmitButton.tsx",
    component_name="SubmitButton",
    user_description_en="Green submit button at bottom of form",
    user_description_ru="Зелёная кнопка отправки внизу формы"
)
```

## Real-World Examples

### Bug Report

```
User: "The save button doesn't work"
```

```python
results = mapper.find_component("save button")
# Found: src/pages/Settings.tsx:67-89
```

### Feature Request

```
User: "Add validation to email field"
```

```python
results = mapper.find_component("email field")
# Found: src/components/EmailInput.tsx:12-34
```

## Integration with MCP

When using with Claude Desktop, it automatically uses:
- `dsm_register_ui_component` - Register components
- `dsm_find_ui_component` - Find by description
- `dsm_update_ui_component` - Update mappings

## Tips

1. Register early
2. Be specific
3. Update regularly
4. Use both languages
5. Consistent naming

---

Built with love by Narelabs - https://narelabs.com
