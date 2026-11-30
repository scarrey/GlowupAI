"""
MobileNetV2 transfer-learning trainer for skin image classification.

Written for the current TensorFlow / Keras 3 API (works on Colab/Kaggle today).
Trains on an image dataset arranged as:
    data/train/<class>/*.jpg
    data/val/<class>/*.jpg

Outputs (into the --out folder, default model/):
    skin_model.keras   the trained model (preprocessing baked in)
    labels.json        class names in output order (so the app maps outputs)

Run:
    python train.py --data_dir data --epochs 15
"""

import argparse
import json
import os


def main():
    import numpy as np
    import tensorflow as tf
    from tensorflow import keras
    from tensorflow.keras import layers

    ap = argparse.ArgumentParser()
    ap.add_argument("--data_dir", default="data")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--img_size", type=int, default=224)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--out", default=os.path.join("model", "skin_model.keras"))
    args = ap.parse_args()

    S = args.img_size
    train_dir = os.path.join(args.data_dir, "train")
    val_dir = os.path.join(args.data_dir, "val")

    train_ds = keras.utils.image_dataset_from_directory(
        train_dir, image_size=(S, S), batch_size=args.batch,
        label_mode="categorical", shuffle=True,
    )
    val_ds = keras.utils.image_dataset_from_directory(
        val_dir, image_size=(S, S), batch_size=args.batch,
        label_mode="categorical", shuffle=False,
    )
    class_names = train_ds.class_names
    num_classes = len(class_names)
    print(f"Classes ({num_classes}): {class_names}")

    AUTOTUNE = tf.data.AUTOTUNE
    train_ds = train_ds.prefetch(AUTOTUNE)
    val_ds = val_ds.prefetch(AUTOTUNE)

    # Data augmentation (helps robustness across lighting / skin tones)
    augment = keras.Sequential([
        layers.RandomFlip("horizontal"),
        layers.RandomRotation(0.08),
        layers.RandomZoom(0.1),
        layers.RandomBrightness(0.2, value_range=(0, 255)),
    ], name="augment")

    base = keras.applications.MobileNetV2(
        input_shape=(S, S, 3), include_top=False, weights="imagenet",
    )
    base.trainable = False

    # Preprocessing is baked INTO the model: it accepts raw [0,255] RGB images
    # and rescales to [-1,1] internally (so inference needs no extra steps).
    inputs = keras.Input(shape=(S, S, 3))
    x = augment(inputs)
    x = layers.Rescaling(1.0 / 127.5, offset=-1)(x)
    x = base(x, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.3)(x)
    x = layers.Dense(128, activation="relu")(x)
    x = layers.Dropout(0.2)(x)
    outputs = layers.Dense(num_classes, activation="softmax")(x)
    model = keras.Model(inputs, outputs)

    model.compile(optimizer=keras.optimizers.Adam(1e-3),
                  loss="categorical_crossentropy", metrics=["accuracy"])

    cb = [
        keras.callbacks.EarlyStopping(patience=4, restore_best_weights=True),
        keras.callbacks.ReduceLROnPlateau(patience=2, factor=0.3),
    ]
    print("\n== Stage 1: feature extraction ==")
    model.fit(train_ds, validation_data=val_ds, epochs=args.epochs, callbacks=cb)

    # Fine-tune the top of the base network
    print("\n== Stage 2: fine-tuning ==")
    base.trainable = True
    for layer in base.layers[:-30]:
        layer.trainable = False
    model.compile(optimizer=keras.optimizers.Adam(1e-5),
                  loss="categorical_crossentropy", metrics=["accuracy"])
    model.fit(train_ds, validation_data=val_ds, epochs=5, callbacks=cb)

    # Evaluation: accuracy, classification report, confusion matrix (M4 deliverables)
    try:
        from sklearn.metrics import classification_report, confusion_matrix
        y_true, y_pred = [], []
        for xb, yb in val_ds:
            probs = model.predict(xb, verbose=0)
            y_pred.extend(np.argmax(probs, axis=1))
            y_true.extend(np.argmax(yb.numpy(), axis=1))
        print("\nConfusion matrix:\n", confusion_matrix(y_true, y_pred))
        print("\n", classification_report(y_true, y_pred, target_names=class_names))
    except Exception as e:  # noqa: BLE001
        print("Skipped detailed metrics:", e)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    model.save(args.out)
    print(f"\nSaved model to {args.out}")

    labels_path = os.path.join(os.path.dirname(args.out), "labels.json")
    with open(labels_path, "w") as f:
        json.dump(class_names, f)
    print(f"Saved labels to {labels_path}: {class_names}")


if __name__ == "__main__":
    main()
