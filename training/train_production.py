import os
import json
import dataclasses
from typing import Any, Dict, List, Union
import torch
from datasets import load_dataset, Audio
from transformers import (
    Wav2Vec2CTCTokenizer, 
    Wav2Vec2FeatureExtractor, 
    Wav2Vec2Processor, 
    Wav2Vec2ForCTC, 
    TrainingArguments, 
    Trainer
)
from transformers.trainer_utils import get_last_checkpoint
from peft import LoraConfig, get_peft_model

# =========================================================
# 1. PRODUCTION CONFIGURATIONS
# =========================================================
MODEL_ID = "./mms_base_model"
DATASET_ID = "manassehzw/shona-waxal-pseudo-labeled"
OUTPUT_DIR = "./shona_mms_production_checkpoints"

# Memory & Batching Controls (this machine has no CUDA GPU, so these are scaled
# for CPU: benchmarked ~20s per forward+backward at batch_size=2 on ~5s clips)
BATCH_SIZE = 2
GRAD_ACCUM = 4        # ~80s/optimizer-step on this CPU; lowered from 8 to keep sessions runnable
LEARNING_RATE = 2e-4
MAX_STEPS = 2000      # Scaled down from 10000 for CPU. Safe to raise later: the
                       # script now resumes from the latest checkpoint each run,
                       # so progress accumulates across multiple training sessions.

os.makedirs(OUTPUT_DIR, exist_ok=True)

# =========================================================
# 2. STREAM & FILTER HIGH-QUALITY SHONA DATA
# =========================================================
print("Initializing dataset stream from Hugging Face...")
# streaming=True downloads files on-the-fly, requiring virtually 0% system RAM
raw_stream = load_dataset(DATASET_ID, split="train", streaming=True)

# Production Filter: Exclude lower confidence tiers to prevent the AI from learning hallucinations
def filter_quality(example):
    return example["pseudo_label_confidence"] in ["very_high", "high"]

# Apply quality filter and resample audio to 16kHz on the fly
filtered_stream = raw_stream.filter(filter_quality)
audio_stream = filtered_stream.cast_column("audio", Audio(sampling_rate=16_000))

# Create a deterministic split out of the stream for Evaluation (first 200 samples)
eval_dataset = audio_stream.take(200)
train_dataset = audio_stream.skip(200)

# =========================================================
# 3. STATIC CHARACTER VOCABULARY MAPPING
# =========================================================
# Standard Shona baseline Latin character alphabet layout
shona_vocab = [
    "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", 
    "n", "o", "p", "r", "s", "t", "u", "v", "w", "y", "z"
]
vocab_dict = {char: idx for idx, char in enumerate(shona_vocab)}
vocab_dict["|"] = len(vocab_dict) # Word delimiter
vocab_dict["[UNK]"] = len(vocab_dict)
vocab_dict["[PAD]"] = len(vocab_dict)

with open("vocab.json", "w", encoding="utf-8") as f:
    json.dump(vocab_dict, f)

tokenizer = Wav2Vec2CTCTokenizer("./vocab.json", unk_token="[UNK]", pad_token="[PAD]", word_delimiter_token="|")
feature_extractor = Wav2Vec2FeatureExtractor(feature_size=1, sampling_rate=16000, padding_value=0.0, do_normalize=True)
processor = Wav2Vec2Processor(feature_extractor=feature_extractor, tokenizer=tokenizer)

# =========================================================
# 4. STREAM PREPROCESSING PIPELINE
# =========================================================
def prepare_dataset(example):
    # Process raw sound waves into normalized input values
    example["input_values"] = processor(example["audio"]["array"], sampling_rate=16000).input_values[0]
    
    # Clean text punctuation and map strings to token ID integers
    clean_text = example["transcript"].strip().lower()
    example["labels"] = processor(text=clean_text).input_ids
    return example

# Apply transformations on the fly as data streams into the GPU
train_data = train_dataset.map(prepare_dataset, remove_columns=["audio", "transcript", "id"])
eval_data = eval_dataset.map(prepare_dataset, remove_columns=["audio", "transcript", "id"])

# =========================================================
# 5. INITIALIZE BASE MODEL & INJECT LORA CHECKPOINTS
# =========================================================
print("Loading MMS 1B Core Weights...")
model = Wav2Vec2ForCTC.from_pretrained(
    MODEL_ID,
    attention_dropout=0.05,
    hidden_dropout=0.05,
    feat_proj_dropout=0.0,
    layerdrop=0.0,
    ctc_loss_reduction="mean",
    pad_token_id=processor.tokenizer.pad_token_id,
    vocab_size=len(processor.tokenizer),
    ignore_mismatched_sizes=True
)
model.freeze_feature_encoder()

# Scale up Rank (r=16) and Alpha (32) for deep learning on 400+ hours of speech
peft_config = LoraConfig(
    r=16,
    lora_alpha=32,
    target_modules=["k_proj", "v_proj", "q_proj", "out_proj"],
    lora_dropout=0.05,
    bias="none",
    modules_to_save=["lm_head"]
)
model = get_peft_model(model, peft_config)
model.print_trainable_parameters()

# =========================================================
# 6. DATA COLLATOR
# =========================================================
@dataclasses.dataclass
class DataCollatorCTCWithPadding:
    processor: Any
    padding: Union[bool, str] = True

    def __call__(self, features: List[Dict[str, Union[List[int], torch.Tensor]]]) -> Dict[str, torch.Tensor]:
        input_features = [{"input_values": feature["input_values"]} for feature in features]
        label_features = [{"input_ids": feature["labels"]} for feature in features]

        batch = self.processor.pad(input_features, padding=self.padding, return_tensors="pt")
        labels_batch = self.processor.pad(labels=label_features, padding=self.padding, return_tensors="pt")

        labels = labels_batch["input_ids"].masked_fill(labels_batch.attention_mask.ne(1), -100)
        batch["labels"] = labels
        return batch

data_collator = DataCollatorCTCWithPadding(processor=processor, padding=True)

# =========================================================
# 7. PRODUCTION CORES & STEP-BASED SAVING ARGUMENTS
# =========================================================
# =========================================================
# 7. PRODUCTION CORES & STEP-BASED SAVING ARGUMENTS
# =========================================================
training_args = TrainingArguments(
    output_dir=OUTPUT_DIR,
    per_device_train_batch_size=BATCH_SIZE,
    per_device_eval_batch_size=BATCH_SIZE,
    gradient_accumulation_steps=GRAD_ACCUM,
    eval_strategy="no",              # Set to "steps" later if you want to evaluate mid-run
    save_strategy="steps",
    save_steps=100,                  # More frequent saves since each step is slow on CPU
    logging_steps=20,
    learning_rate=LEARNING_RATE,
    max_steps=MAX_STEPS,             # Halts execution loop safely at maximum milestone step
    fp16=False,                       # Hardware acceleration using float16 mixed precision
    warmup_steps=200,                # Scaled down proportionally with MAX_STEPS
    save_total_limit=5,              # Keeps only the 5 newest saves to save disk space
    report_to="tensorboard",         # Automatically logs to the tensorboard output tracks
    dataloader_pin_memory=False,     # No accelerator on this machine; the pin-memory thread
                                      # is dead weight on CPU and has caused a native segfault here
    dataloader_num_workers=0,        # Single-process data loading, avoids extra worker/thread churn
)


trainer = Trainer(
    model=model,
    data_collator=data_collator,
    args=training_args,
    train_dataset=train_data,
    eval_dataset=eval_data,
    processing_class=processor.feature_extractor,
)

# =========================================================
# 8. EXECUTION EXPORT
# =========================================================
if __name__ == "__main__":
    print("Launching production Shona training pipeline script...")

    # Resume from the latest checkpoint if one exists, so progress accumulates
    # across multiple runs instead of restarting from the base model each time.
    last_checkpoint = get_last_checkpoint(OUTPUT_DIR) if os.path.isdir(OUTPUT_DIR) else None
    if last_checkpoint is not None:
        print(f"Resuming from checkpoint: {last_checkpoint}")
    trainer.train(resume_from_checkpoint=last_checkpoint)

    # Save the absolute final calibrated production adapter build
    final_path = "./shona_mms_final_production_adapter"
    model.save_pretrained(final_path)
    processor.save_pretrained(final_path)
    print(f"Success! Final model exported to: {final_path}")
