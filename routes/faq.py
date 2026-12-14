# FAQ page: answers common questions about TopDeck.

from flask import Blueprint, render_template, session, url_for

from helpers import track

faq = Blueprint('faq', __name__)


@faq.route('/faq')
def faq_page():
    track('page_view', page='faq')
    session['back_to'] = [url_for('faq.faq_page'), 'FAQ']
    return render_template('faq.html')