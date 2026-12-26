import unittest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from appearance import LimitCombo, RoundMenu, STYLE, DARK


class PopupTest(unittest.TestCase):
    def setUp(self):
        self.app=QApplication.instance() or QApplication([])
        self.old=self.app.styleSheet(),self.app.property('night')
        self.combo=LimitCombo()
        self.combo.addItems(['8','16','32','64','128','256'])
        self.combo.setCurrentIndex(5)
        self.combo.show()

    def tearDown(self):
        self.combo.hidePopup()
        self.combo.close()
        self.app.setProperty('night',self.old[1])
        self.app.setStyleSheet(self.old[0])
        self.app.processEvents()

    def test_popup_corners_and_click(self):
        for dark in (False,True):
            self.app.setProperty('night',dark)
            self.app.setStyleSheet(STYLE+(DARK if dark else ''))
            QTest.mouseClick(self.combo,Qt.MouseButton.LeftButton)
            QTest.qWait(100)
            menu=self.app.activePopupWidget()
            self.assertIsInstance(menu,RoundMenu)
            img=menu.grab().toImage()
            for x in (0,img.width()-1):
                for y in (0,img.height()-1):
                    self.assertEqual(img.pixelColor(x,y).alpha(),0)
            d=round(menu.margin*img.devicePixelRatio())
            self.assertLess(img.pixelColor(d,d).alpha(),100)
            self.assertEqual(img.pixelColor(img.width()//2,img.height()//2).alpha(),255)
            QTest.mouseClick(menu,Qt.MouseButton.LeftButton,pos=menu.actionGeometry(menu.actions()[2]).center())
            self.assertEqual(self.combo.currentText(),'32')
            self.assertIsNone(self.combo.popup_menu)

    def test_keyboard(self):
        QTest.keyClick(self.combo,Qt.Key.Key_Space)
        menu=self.combo.popup_menu
        QTest.keyClick(menu,Qt.Key.Key_Up)
        QTest.keyClick(menu,Qt.Key.Key_Escape)
        self.assertEqual(self.combo.currentText(),'256')
        QTest.keyClick(self.combo,Qt.Key.Key_Down,Qt.KeyboardModifier.AltModifier)
        menu=self.combo.popup_menu
        QTest.keyClick(menu,Qt.Key.Key_Up)
        QTest.keyClick(menu,Qt.Key.Key_Return)
        self.assertEqual(self.combo.currentText(),'128')
