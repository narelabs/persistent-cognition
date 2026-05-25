"""Test Unicode support in DSM."""
from dsm import DynamicSegmentedMemory

# Create memory
memory = DynamicSegmentedMemory(".dsm/unicode-test.json")

# Test Russian text
memory.write(
    "Система персистентной когнитивной памяти для AI агентов",
    category_path="Тестирование → Кириллица",
    importance=0.9,
)

# Test Chinese text
memory.write(
    "人工智能的持久认知记忆系统",
    category_path="测试 → 中文",
    importance=0.9,
)

# Test emoji
memory.write(
    "DSM supports emoji! 🚀 🧠 💾 ✨",
    category_path="Testing → Emoji",
    importance=0.8,
)

# Test mixed
memory.write(
    "Multilingual support: English, Русский, 中文, العربية, 日本語",
    category_path="Testing → Multilingual",
    importance=0.9,
)

memory.save()

# Query
context = memory.active_context("персистентная память", k=2)
print(context.context_text)

print("\n" + "="*50)
print("Stats:", memory.stats())
