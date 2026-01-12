## Please open command prompt first
1. Go to fastapiApp
```zsh
cd fastapiApp
```
2. Go to the Service
```zsh
cd kpi-report
```
3. Create a Virtual Environment
```zsh
python -m venv venv
```
4. Activate the Virtual Environment
```zsh
venv\Scripts\activate
```
5. Install dependencies
```zsh
pip install -r requirements.txt
```
6. Start FastAPI process
```zsh
 uvicorn main:app --reload
```
7. Open local API docs [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
