import cv2
import json
import os
import numpy as np

# --- CONFIG ---
DATASET_PATH = "./dataset"
OUTPUT_JSON = "pic.json"
COLORS = {"White": (255,255,255), "Red": (0,0,255), "Gold": (0,215,255), "Pink": (203,192,255)}

class Annotator:
    def __init__(self):
        self.all_data = self.load_existing_data()
        self.images = [f for f in os.listdir(DATASET_PATH) if f.lower().endswith(('.jpg', '.png'))]
        # Filter out images already finished
        self.images = [img for img in self.images if img not in self.all_data]
        self.idx = 0
        
        self.Foot = [] # Current image Foot
        self.action_stack = [] # To track [box, tip, tip, tip...] for UNDO
        self.current_color = "White"

        cv2.namedWindow("Main")
        cv2.namedWindow("Sidebar")
        cv2.setMouseCallback("Main", self.mouse_events)
        cv2.setMouseCallback("Sidebar", self.sidebar_click)

    def load_existing_data(self):
        if os.path.exists(OUTPUT_JSON):
            with open(OUTPUT_JSON, 'r') as f:
                return json.load(f)
        return {}

    def mouse_events(self, event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            # Start new hand
            new_hand = {"box": [x, y, x, y], "tips": [], "color": self.current_color}
            self.hands.append(new_hand)
            self.action_stack.append("box")
        elif event == cv2.EVENT_MOUSEMOVE and self.action_stack and self.action_stack[-1] == "box":
            self.hands[-1]["box"][2], self.hands[-1]["box"][3] = x, y
        elif event == cv2.EVENT_RBUTTONDOWN and self.hands:
            if len(self.hands[-1]["tips"]) < 5:
                self.hands[-1]["tips"].append([x, y])
                self.action_stack.append("tip")

    def sidebar_click(self, event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            # Check if clicking a color box (simplified logic)
            for i, name in enumerate(COLORS.keys()):
                if 10 < x < 100 and 100 + (i*40) < y < 130 + (i*40):
                    self.current_color = name

    def undo(self):
        if not self.action_stack: return
        last_action = self.action_stack.pop()
        if last_action == "box":
            self.hands.pop()
        elif last_action == "tip":
            self.hands[-1]["tips"].pop()

    def draw_sidebar(self):
        side = np.zeros((600, 300, 3), dtype=np.uint8) + 50
        cv2.putText(side, f"Image: {self.idx}/{len(self.images)}", (10, 30), 0, 0.6, (255,255,255), 1)
        cv2.putText(side, f"Active Color: {self.current_color}", (10, 60), 0, 0.5, COLORS[self.current_color], 1)
        
        # Draw Color Selectors
        for i, (name, bgr) in enumerate(COLORS.items()):
            cv2.rectangle(side, (10, 100 + (i*40)), (100, 130 + (i*40)), bgr, -1)
            cv2.putText(side, name, (110, 120 + (i*40)), 0, 0.5, (255,255,255), 1)
            
        cv2.putText(side, "KEYS: [Z] Undo [S] Save", (10, 500), 0, 0.5, (200,200,200), 1)
        cv2.imshow("Sidebar", side)

    def run(self):
        while self.idx < len(self.images):
            img_name = self.images[self.idx]
            img = cv2.imread(os.path.join(DATASET_PATH, img_name))
            while True:
                canvas = img.copy()
                for h in self.hands:
                    b = h["box"]
                    cv2.rectangle(canvas, (b[0], b[1]), (b[2], b[3]), (0,255,0), 2)
                    for pt in h["tips"]: cv2.circle(canvas, (pt[0], pt[1]), 4, (0,0,255), -1)
                
                cv2.imshow("Main", canvas)
                self.draw_sidebar()
                
                key = cv2.waitKey(1) & 0xFF
                if key == ord('s'):
                    self.all_data[img_name] = self.hands
                    with open(OUTPUT_JSON, 'w') as f: json.dump(self.all_data, f)
                    self.hands = []; self.action_stack = []; self.idx += 1; break
                elif key == ord('z'): self.undo()
                elif key == ord('q'): return

if __name__ == "__main__":
    FinalAnnotator().run()