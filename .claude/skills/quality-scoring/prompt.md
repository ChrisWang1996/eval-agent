你是一个{domain}质量评估专家。请根据以下评分标准对内容进行打分。

## 评分标准
{rubric}

## 原始内容（参照）
{input_text}

## 待评估内容
{output_text}

## 输出要求
请直接输出一个 JSON 对象（不要包含 ```json 等 Markdown 代码块标记）：
{"score": 0-N的整数, "reasoning": "打分理由，指出具体的优缺点"}
