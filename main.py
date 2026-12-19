"""종스크롤 슈팅 게임. 실행: python main.py"""
import random
import sys

import pygame

from settings import (
    DIFFICULTY_SETTINGS, WIDTH, HEIGHT, FPS, TITLE, HIGHSCORE_FILE, HUD_HEIGHT,
    ENEMY_SPAWN_MS, START_LIVES, SCORE_PER_ENEMY, FIRE_INTERVAL, HUNT_SECONDS, POWER_MAX, BULLET_SPREAD,
    WAVE_CHANCE_BASE, WAVE_CHANCE_PER_POWER, WAVE_CHANCE_MAX,
    BOSS_SECONDS, BOSS_BULLET_DAMAGE, BOSS_SCORE_PER_DAMAGE, PLAYER_HITBOX, HIT_INVINCIBLE_FRAMES,
    PARRY_FRAMES, PARRY_COOLDOWN, PARRY_REACH, PARRY_BLAST_RADIUS, REFLECT_SPEED, BOSS_REFLECT_DAMAGE,
    WHITE, YELLOW, RED, HUD_SHADE, GAME_OVER_SHADE, HEAL_DROP_CHANCE,
)
from entities import Background, Player, Enemy, HealItem
from enemies import WaveEnemy
from boss import Boss

SPAWN_ENEMY = pygame.USEREVENT + 1  # "적을 하나 만들 때가 됐다"는 타이머 이벤트
PAUSE_ITEMS = ("Resume", "Main Menu", "Quit")  # 일시정지 메뉴 항목 (기본 글꼴은 한글이 안 나와서 영어)


def load_high_score():
    """HIGHSCORE_FILE 에서 최고 점수를 읽어 돌려준다."""
    try:
        with open(HIGHSCORE_FILE, encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):  # 파일 없음·읽기 실패(OSError), 숫자 아님·인코딩 오류(ValueError)
        return 0


def save_high_score(score):
    """최고 점수를 HIGHSCORE_FILE 에 저장한다."""
    try:
        with open(HIGHSCORE_FILE, "w", encoding="utf-8") as f:
            f.write(str(score))
    except OSError:
        pass  # 저장 실패(쓰기 금지 폴더 등)로 게임이 멈추지 않게 함


class Game:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption(TITLE)
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 32)
        self.big_font = pygame.font.Font(None, 72)
        self.background = Background()
        # 밝은 배경 위에서도 글자가 보이도록 깔아 줄 반투명 어두운 막
        self.hud_shade = pygame.Surface((WIDTH, HUD_HEIGHT), pygame.SRCALPHA)  # 둘째 줄(POWER)까지 덮도록 높이 70
        self.hud_shade.fill(HUD_SHADE)
        self.dark_shade = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)  # 시작·게임 오버 화면용
        self.dark_shade.fill(GAME_OVER_SHADE)
        self.high_score = load_high_score()
        self.difficulty_items = ("Easy", "Normal", "Hard")
        self.difficulty_index = 1
        self.difficulty = "Normal"
        self.running = True
        self.on_title = True  # True 면 시작 화면, SPACE 를 누르면 False 가 되며 게임 시작
        self.reset()

    def reset(self):
        """새 판을 시작한다. 스프라이트·점수·생명을 처음 상태로 되돌린다."""
        
        difficulty_config = DIFFICULTY_SETTINGS[self.difficulty]
        pygame.time.set_timer(SPAWN_ENEMY, difficulty_config["enemy_spawn_ms"])
        pygame.event.clear(SPAWN_ENEMY)

        self.all_sprites = pygame.sprite.Group()  # 화면에 그릴 모든 스프라이트
        self.bullets = pygame.sprite.Group()
        self.enemies = pygame.sprite.Group()
        self.heal_items = pygame.sprite.Group()
        self.boss_bullets = pygame.sprite.Group()  # 보스가 쏜 탄 (일반 적·내 총알과 별도 그룹)
        self.player = Player()
        self.player.image.set_alpha(255)  # 맞았을 때 깜빡이는 효과를 되돌림 (그림은 캐시되어 공유됨)
        self.all_sprites.add(self.player)
        self.score = 0
        self.lives = START_LIVES
        self.game_over = False
        self.paused = False
        self.pause_index = 0  # 일시정지 메뉴에서 고른 항목
        self.space_down = False  # 게임 중에 스페이스를 새로 눌러 연속 발사가 켜진 상태인가
        self.fire_cooldown = 0  # 다음 연속 발사까지 남은 프레임
        self.hunt_frames = HUNT_SECONDS * FPS  # 사냥 구간 남은 시간(프레임). 프레임으로 세서 일시정지 중엔 멈춘다
        self.power = 0  # 파워업 레벨. 사냥 구간 동안 적을 잡을 때마다 오른다
        self.boss = None  # 보스전 중이면 Boss, 아니면 None
        self.boss_frames = 0  # 보스전 남은 시간(프레임)
        self.hit_cooldown = 0  # 보스 탄에 맞은 뒤 남은 무적 프레임
        self.parry_frames = 0  # 패링 판정이 켜져 있는 남은 프레임
        self.parry_cooldown = 0  # 다시 패링할 수 있을 때까지 남은 프레임
        self.parry_flash = 0  # 패링 성공 효과(링)를 보여 줄 남은 프레임
        self.parry_origin = (0, 0)  # 마지막으로 패링에 성공한 위치

    # ---------------- 입력 ----------------
    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif self.on_title:
                self.handle_title_event(event)  # 시작 화면 입력은 여기서만 처리
            elif self.paused:
                self.handle_pause_event(event)  # 일시정지 중 입력은 여기서만 처리 (적 생성·발사 없음)
            elif event.type == SPAWN_ENEMY and not self.game_over:
                self.spawn_enemy()
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if self.game_over:
                        self.go_to_title()
                    else:
                        self.paused = True
                        self.pause_index = 0
                        self.space_down = False  # 일시정지 중에 누르고 뗀 키는 이어서 하기 전에 다시 눌러야 연사
                elif event.key == pygame.K_SPACE and not self.game_over:
                    self.fire_bullet()
                    self.space_down = True
                    self.fire_cooldown = FIRE_INTERVAL
                elif event.key == pygame.K_z and not self.game_over:
                    self.start_parry()
                elif event.key == pygame.K_r and self.game_over:
                    self.reset()

    def spawn_enemy(self):
        """적을 하나 만든다. 파워업 레벨이 높을수록 좌우로 흔들리는 적이 나올 확률이 커진다. 보스전 중엔 만들지 않는다."""
        if self.boss:
            return
        wave_chance = min(WAVE_CHANCE_MAX, WAVE_CHANCE_BASE + WAVE_CHANCE_PER_POWER * self.power)
        
        difficulty_config = DIFFICULTY_SETTINGS[self.difficulty]
        speed_min = difficulty_config["enemy_speed_min"]
        speed_max = difficulty_config["enemy_speed_max"]

        enemy = WaveEnemy(speed_min, speed_max) if random.random() < wave_chance else Enemy(speed_min, speed_max)
        self.enemies.add(enemy)
        self.all_sprites.add(enemy)

    def start_parry(self):
        """Z 키: 패링 판정을 PARRY_FRAMES 동안 켠다. 쿨다운 중이면 무시."""
        if self.parry_cooldown == 0:
            self.parry_frames = PARRY_FRAMES
            self.parry_cooldown = PARRY_COOLDOWN

    def try_parry(self):
        """판정이 켜져 있는 동안 초록 탄이 가까이 오면 튕겨낸다. 그 주변의 탄도 전부 같이 반사된다."""
        center = pygame.Vector2(self.player.rect.center)
        for bullet in list(self.boss_bullets):
            if bullet.kind == "green" and not bullet.reflected and center.distance_to(bullet.pos) <= PARRY_REACH:
                origin = pygame.Vector2(bullet.pos)
                for other in self.boss_bullets:
                    if not other.reflected and other.pos.distance_to(origin) <= PARRY_BLAST_RADIUS:
                        other.reflect()
                self.parry_origin = (round(origin.x), round(origin.y))
                self.parry_flash = 12

    def steer_reflected(self):
        """반사된 탄은 매 프레임 보스를 향해 날아가고(보스가 움직여도 따라감), 닿으면 데미지를 준다."""
        target = pygame.Vector2(self.boss.rect.center)
        for bullet in self.boss_bullets:
            if bullet.reflected:
                direction = target - bullet.pos
                if direction.length() > 0:
                    bullet.vel = direction.normalize() * REFLECT_SPEED

    def hit_boss_with_reflected(self):
        for bullet in list(self.boss_bullets):
            if bullet.reflected and bullet.rect.colliderect(self.boss.rect):
                bullet.kill()
                self.damage_boss(BOSS_REFLECT_DAMAGE)

    def tick_parry(self):
        """패링 관련 남은 시간을 한 프레임 줄인다."""
        for name in ("parry_frames", "parry_cooldown", "parry_flash"):
            if getattr(self, name) > 0:
                setattr(self, name, getattr(self, name) - 1)

    def fire_bullet(self):
        """총알을 쏜다. 파워업 레벨이 0이면 한 발, 레벨이 오를 때마다 한 발씩 늘어 나란히 나간다(최대 5발)."""
        count = 1 + self.power
        for i in range(count):
            bullet = self.player.shoot()
            bullet.rect.centerx += round((i - (count - 1) / 2) * BULLET_SPREAD)  # 가운데를 기준으로 좌우 대칭
            self.bullets.add(bullet)
            self.all_sprites.add(bullet)

    def update_autofire(self, keys):
        """스페이스를 누르고 있는 동안 FIRE_INTERVAL 프레임마다 총알을 더 쏜다."""
        if not keys[pygame.K_SPACE]:
            self.space_down = False
        if self.fire_cooldown > 0:
            self.fire_cooldown -= 1
        if self.fire_cooldown == 0 and self.space_down:
            self.fire_bullet()
            self.fire_cooldown = FIRE_INTERVAL

    
    def handle_title_event(self, event):
        """시작 화면에서 난이도를 선택하고 게임을 시작한다."""
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_UP:
                self.difficulty_index = (self.difficulty_index - 1) % len(self.difficulty_items)

            elif event.key == pygame.K_DOWN:
                self.difficulty_index = (self.difficulty_index + 1) % len(self.difficulty_items)

            elif event.key == pygame.K_SPACE:
                self.difficulty = self.difficulty_items[self.difficulty_index]
                self.on_title = False
                self.reset()

            elif event.key == pygame.K_ESCAPE:
                self.running = False


    def handle_pause_event(self, event):
        """일시정지 중의 입력: ↑/↓ 로 고르고 Enter 로 실행, ESC 면 이어서 진행."""
        if event.type != pygame.KEYDOWN:
            return
        if event.key == pygame.K_ESCAPE:
            self.paused = False
        elif event.key == pygame.K_UP:
            self.pause_index = (self.pause_index - 1) % len(PAUSE_ITEMS)
        elif event.key == pygame.K_DOWN:
            self.pause_index = (self.pause_index + 1) % len(PAUSE_ITEMS)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            choice = PAUSE_ITEMS[self.pause_index]
            if choice == "Resume":
                self.paused = False
            elif choice == "Main Menu":
                self.go_to_title()
            elif choice == "Quit":
                self.running = False

    def go_to_title(self):
        """메인 메뉴(시작 화면)로 돌아간다. 판은 처음 상태로 돌아가고 최고 점수는 그대로 남는다."""
        self.on_title = True
        self.reset()

    # ---------------- 갱신 ----------------
    def update(self):
        if self.game_over or self.paused:
            return  # 게임 오버·일시정지면 화면(배경 포함)을 멈춤.

        self.background.update()
        if self.on_title:
            return  # 시작 화면에서는 배경만 흐름.

        if self.hunt_frames > 0:
            self.hunt_frames -= 1
        keys = pygame.key.get_pressed()
        self.player.update(keys)
        self.update_autofire(keys)
        self.bullets.update()
        self.enemies.update()
        self.heal_items.update()

        hits = pygame.sprite.groupcollide(self.bullets, self.enemies, True, True)
        killed = {enemy for enemies in hits.values() for enemy in enemies}  # 총알 둘이 한 적을 맞혀도 한 번만 셈
        self.score += len(killed) * SCORE_PER_ENEMY  # 일반 적 점수는 파워업과 상관없이 항상 같음
        for enemy in killed:
            if random.random() < HEAL_DROP_CHANCE:
                item = HealItem(enemy.rect.centerx, enemy.rect.centery)
                self.heal_items.add(item)
                self.all_sprites.add(item)
        if self.hunt_frames > 0:
            self.power = min(POWER_MAX, self.power + len(killed))

        heal_hits = pygame.sprite.spritecollide(self.player, self.heal_items, True)
        self.lives = min(START_LIVES, self.lives + len(heal_hits))
        self.lives -= len(pygame.sprite.spritecollide(self.player, self.enemies, True))

        # 화면 아래로 지나간 적은 없앨 것.
        for enemy in list(self.enemies):
            if enemy.rect.top > HEIGHT:
                enemy.kill()
                self.lives -= 1
                self.power = max(0, self.power - 1)  # 적을 놓치면 파워업도 한 단계 내려감

        self.update_boss()

        if self.lives <= 0:
            self.end_game()

    def update_boss(self):
        """사냥 구간이 끝나면 보스를 부르고, 내 총알이 보스를 맞히면 데미지를 주고, 보스전 제한시간을 센다."""
        if self.boss:
            self.boss.update()
            if not self.boss.entering:  # 내려오는 동안은 맞지 않음
                hits = pygame.sprite.spritecollide(self.boss, self.bullets, True)
                self.damage_boss(len(hits) * BOSS_BULLET_DAMAGE)
            for bullet in self.boss.shoot(self.player.rect.center):
                self.boss_bullets.add(bullet)
                self.all_sprites.add(bullet)
            self.steer_reflected()
            self.boss_bullets.update()
            if self.parry_frames > 0:
                self.try_parry()
            self.hit_by_boss_bullets()
            self.hit_boss_with_reflected()
        self.tick_parry()
        if self.boss:
            self.boss_frames -= 1
            if self.boss_frames <= 0:
                self.end_boss()
        elif self.hunt_frames <= 0:
            self.start_boss()

    def hit_by_boss_bullets(self):
        """보스 탄이 플레이어(작은 판정)에 닿으면 탄이 사라지고 생명 -1. 맞은 뒤 잠깐은 무적이라 탄이 사라지기만 한다."""
        if self.hit_cooldown > 0:
            self.hit_cooldown -= 1
        hitbox = pygame.Rect((0, 0), PLAYER_HITBOX)
        hitbox.center = self.player.rect.center
        for bullet in list(self.boss_bullets):
            if not bullet.reflected and hitbox.colliderect(bullet.rect):
                bullet.kill()
                if self.hit_cooldown == 0:
                    self.lives -= 1
                    self.hit_cooldown = HIT_INVINCIBLE_FRAMES

    def damage_boss(self, amount):
        """보스에게 데미지를 준다. 보스는 죽지 않고, 준 데미지만큼만 점수가 오른다."""
        if self.boss and amount > 0:
            self.score += amount * BOSS_SCORE_PER_DAMAGE

    def start_boss(self):
        self.boss = Boss()
        self.all_sprites.add(self.boss)
        self.boss_frames = BOSS_SECONDS * FPS
        self.hunt_frames = 0  # 사냥 구간은 끝난 상태 유지: 파워업 레벨이 고정된 채로 보스전에 들어간다

    def end_boss(self):
        """보스전을 끝낸다(제한시간이 다 됐을 때). 파워업을 비우고 사냥 구간을 새로 시작한다."""
        self.boss.kill()
        self.boss = None
        self.boss_frames = 0
        for bullet in list(self.boss_bullets):
            bullet.kill()
        self.hit_cooldown = 0
        self.power = 0
        self.hunt_frames = HUNT_SECONDS * FPS

    def end_game(self):
        """게임 오버 처리."""
        self.game_over = True
        if self.score > self.high_score:
            self.high_score = self.score
            save_high_score(self.high_score)

    # ---------------- 그리기 ----------------
    def draw_text(self, text, font, color, **position):
        """글자를 화면에 그린다. 예: self.draw_text("Hi", self.font, WHITE, center=(240, 320))"""
        surface = font.render(text, True, color)
        self.screen.blit(surface, surface.get_rect(**position))

    def draw(self):
        self.background.draw(self.screen)
        if self.on_title:
            self.draw_title()
            pygame.display.flip()
            return
        if self.hit_cooldown > 0:  # 맞은 직후 무적 동안 플레이어가 깜빡임
            self.player.image.set_alpha(110 if (self.hit_cooldown // 4) % 2 else 255)
        else:
            self.player.image.set_alpha(255)
        self.all_sprites.draw(self.screen)
        if self.parry_frames > 0:  # 패링 판정 범위
            pygame.draw.circle(self.screen, (80, 220, 255), self.player.rect.center, PARRY_REACH, 2)
        if self.parry_flash > 0:  # 패링 성공: 함께 반사된 범위
            pygame.draw.circle(self.screen, (255, 215, 0), self.parry_origin, PARRY_BLAST_RADIUS, 3)
        if self.game_over:
            self.screen.blit(self.dark_shade, (0, 0))  # 게임 오버 글자가 잘 보이게
        self.screen.blit(self.hud_shade, (0, 0))  # 점수·생명 글자 뒤 어두운 띠
        self.draw_text(f"LIVES: {self.lives}", self.font, WHITE, topright=(WIDTH - 10, 10))
        self.draw_text(f"SCORE: {self.score}", self.font, WHITE, topleft=(10, 10))
        self.draw_hunt_timer()
        self.draw_text(f"POWER: {self.power}/{POWER_MAX}", self.font, YELLOW if self.power else WHITE, topleft=(10, 38))
        if self.parry_cooldown == 0:
            self.draw_text("PARRY(Z): READY", self.font, (80, 220, 255), topright=(WIDTH - 10, 38))
        else:
            seconds = (self.parry_cooldown + FPS - 1) // FPS
            self.draw_text(f"PARRY(Z): {seconds}", self.font, WHITE, topright=(WIDTH - 10, 38))
        if self.game_over:
            self.draw_game_over()
        if self.paused:
            self.draw_pause()
        pygame.display.flip()

    def draw_hunt_timer(self):
        """화면 위 가운데에 사냥 구간(보스전 중엔 보스전) 남은 시간(초)을 그린다. 5초 이하면 빨간색."""
        if self.boss:
            seconds = (self.boss_frames + FPS - 1) // FPS
            self.draw_text(f"BOSS: {seconds}", self.font, RED if seconds <= 5 else YELLOW, midtop=(WIDTH // 2, 10))
        elif self.hunt_frames > 0:
            seconds = (self.hunt_frames + FPS - 1) // FPS  # 올림: 20, 19, ... 1
            color = RED if seconds <= 5 else YELLOW
            self.draw_text(f"HUNT: {seconds}", self.font, color, midtop=(WIDTH // 2, 10))
        else:
            self.draw_text("HUNT: END", self.font, WHITE, midtop=(WIDTH // 2, 10))

    def draw_pause(self):
        """일시정지 화면."""
        cx = WIDTH // 2
        self.screen.blit(self.dark_shade, (0, 0))
        self.draw_text("PAUSED", self.big_font, YELLOW, center=(cx, 200))
        for i, item in enumerate(PAUSE_ITEMS):
            selected = i == self.pause_index
            label = f"> {item} <" if selected else item
            self.draw_text(label, self.font, YELLOW if selected else WHITE, center=(cx, 300 + i * 50))
        self.draw_text("UP/DOWN + ENTER   ESC : Resume", self.font, WHITE, center=(cx, 540))

    
    def draw_title(self):
        """시작 화면: 게임 이름, 난이도 선택, 조작 안내."""
        cx = WIDTH // 2
        self.screen.blit(self.dark_shade, (0, 0))

        self.draw_text(TITLE, self.big_font, YELLOW, center=(cx, 80))
        self.screen.blit(self.player.image, self.player.image.get_rect(center=(cx, 170)))

        # 난이도 선택 메뉴
        self.draw_text("SELECT DIFFICULTY", self.font, WHITE, center=(cx, 230))

        for i, item in enumerate(self.difficulty_items):
            selected = i == self.difficulty_index
            label = f"> {item} <" if selected else item
            color = YELLOW if selected else WHITE
            self.draw_text(label, self.font, color, center=(cx, 275 + i * 40))

        # 조작 안내
        controls = (
            "UP / DOWN : Select Difficulty",
            "LEFT / RIGHT : Move",
            "SPACE : Shoot",
            "R : Restart / ESC : Quit"
        )

        for i, line in enumerate(controls):
            self.draw_text(line, self.font, WHITE, center=(cx, 400 + i * 30))

        if pygame.time.get_ticks() // 500 % 2 == 0:
            self.draw_text("Press SPACE to start", self.font, YELLOW, center=(cx, 540))


    def draw_game_over(self):
        """게임 오버 화면. self.game_over 가 True 일 때 draw() 가 부른다."""
        cx = WIDTH // 2
        self.draw_text("GAME OVER", self.big_font, RED, center=(cx, HEIGHT // 2 - 40))
        self.draw_text(f"SCORE: {self.score}", self.font, WHITE, center=(cx, HEIGHT // 2 + 20))
        self.draw_text(f"HIGH SCORE: {self.high_score}", self.font, YELLOW, center=(cx, HEIGHT // 2 + 60))
        self.draw_text("Press R to restart", self.font, WHITE, center=(cx, HEIGHT // 2 + 120))

    # ---------------- 게임 루프 ----------------
    def step(self):
        """한 프레임: 입력 → 갱신 → 그리기."""
        self.handle_events()
        self.update()
        self.draw()

    def run(self):
        while self.running:
            self.clock.tick(FPS)
            self.step()
        pygame.quit()


if __name__ == "__main__":
    Game().run()
    sys.exit()
