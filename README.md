# ThinkFeed – Setup Guide

Follow the steps below to set up and run the project successfully.

---

## 1. Clone the Repository

```bash
git clone <repository-url>
cd ThinkFeed
Unzip data/Arxvi.zip 
```

---

## 2. Create a Virtual Environment (Recommended)

### Windows

```bash
python -m venv venv
venv\Scripts\activate
```

### Linux / macOS

```bash
python3 -m venv venv
source venv/bin/activate
```

---

## 3. Install Dependencies

```bash
pip install -r requirements.txt
```

---

## 4. Create a `.env` File

Create a file named `.env` in the project root and add the following:

```env
SECRET_KEY=#Redbullrb20
DEBUG=True
MONGO_URI=mongodb://localhost:27017
MONGO_DB=thinkfeed
```

---

## 5. Prepare the Dataset

Open **`data_cleaning.py`** (or the notebook version if applicable) and execute **each cell sequentially**.

> **Important:** Run the cells one by one in order. Do not skip any cell.

---

## 6. Train the Recommendation Model

Open **`train_recommender.py`** and execute **each cell sequentially**.

This process will generate the trained recommendation model and required files.

---

## 7. Verify the `models` Folder

After training completes, ensure that a **`models`** folder has been created in the project directory.

If the folder exists, proceed with the Django setup.

---

## 8. Apply Database Migrations

Create migrations:

```bash
python manage.py makemigrations
```

Apply migrations:

```bash
python manage.py migrate
```

---

## 9. Run the Development Server

```bash
python manage.py runserver
```

The application will be available at:

```
http://127.0.0.1:8000/
```

---

# Setup Summary

Run the following in order:

1. Create and activate a virtual environment.
2. Install dependencies.
3. Create the `.env` file.
4. Run **`data_cleaning.py`** cell by cell.
5. Run **`train_recommender.py`** cell by cell.
6. Verify that the **`models`** folder has been generated.
7. Execute:

```bash
python manage.py makemigrations
python manage.py migrate
python manage.py runserver
```

---

## Notes

- Make sure **MongoDB** is running locally before starting the server.
- Do not skip the data cleaning or model training steps, as the recommendation engine depends on the generated model files.
- If the `models` folder is missing, rerun the training script before attempting to start the Django application.