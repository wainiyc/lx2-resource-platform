# -*- coding: utf-8 -*-
"""gunicorn 入口：gunicorn -w 2 -b 127.0.0.1:5000 wsgi:app"""
from app import app

application = app

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False, threaded=True)
