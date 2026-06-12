
DROP DATABASE IF EXISTS survey_system;
CREATE DATABASE survey_system;
USE survey_system;

CREATE TABLE surveys (
    id INT PRIMARY KEY AUTO_INCREMENT,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE questions (
    id INT PRIMARY KEY AUTO_INCREMENT,
    survey_id INT NOT NULL,
    question_text TEXT NOT NULL,
    question_order INT NOT NULL,
    question_type ENUM('single_choice', 'multiple_choice') NOT NULL,
    FOREIGN KEY (survey_id) REFERENCES surveys(id) ON DELETE CASCADE,
    UNIQUE KEY uk_questions_survey_order (survey_id, question_order)
);

CREATE TABLE options (
    id INT PRIMARY KEY AUTO_INCREMENT,
    question_id INT NOT NULL,
    option_text TEXT NOT NULL,
    option_order INT NOT NULL,
    FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
    UNIQUE KEY uk_options_question_order (question_id, option_order),
    UNIQUE KEY uk_options_question_id (question_id, id)
);

CREATE TABLE sessions (
    id INT PRIMARY KEY AUTO_INCREMENT,
    token VARCHAR(255) UNIQUE NOT NULL,
    gender ENUM('Men', 'Women', 'prefer_not_to_say') NOT NULL,
    age INT NOT NULL CHECK (age BETWEEN 1 AND 140),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE answers (
    id INT PRIMARY KEY AUTO_INCREMENT,
    session_id INT NOT NULL,
    survey_id INT NOT NULL,
    question_id INT NOT NULL,
    option_id INT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (survey_id) REFERENCES surveys(id) ON DELETE CASCADE,
    FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
    FOREIGN KEY (option_id) REFERENCES options(id) ON DELETE CASCADE,
    UNIQUE KEY uk_answers_session_question_option (session_id, question_id, option_id)
);

CREATE INDEX idx_questions_survey_id ON questions(survey_id);
CREATE INDEX idx_options_question_id ON options(question_id);
CREATE INDEX idx_answers_session_id ON answers(session_id);
CREATE INDEX idx_answers_survey_id ON answers(survey_id);
CREATE INDEX idx_answers_question_id ON answers(question_id);
CREATE INDEX idx_answers_option_id ON answers(option_id);
CREATE INDEX idx_sessions_token ON sessions(token);
CREATE INDEX idx_sessions_gender ON sessions(gender);
CREATE INDEX idx_sessions_age ON sessions(age);

INSERT INTO surveys (title, description) VALUES 
('Тестовый опрос', 'Опрос для тестирования системы'),
('Опрос об удовлетворенности сервисом', 'Измерение уровня удовлетворенности клиентов'),
('Исследование покупательских привычек', 'Анализ поведения потребителей');

INSERT INTO questions (survey_id, question_text, question_order, question_type) VALUES 
(1, 'Как вы узнали о нашем сервисе?', 1, 'single_choice'),
(1, 'Какими функциями вы пользуетесь?', 2, 'multiple_choice'),
(1, 'Насколько вы довольны нашим сервисом?', 3, 'single_choice'),
(1, 'Как часто вы пользуетесь нашим приложением?', 4, 'single_choice'),
(1, 'Что можно улучшить в нашем сервисе?', 5, 'multiple_choice');

INSERT INTO options (question_id, option_text, option_order) VALUES 
(1, 'Через друзей', 1),
(1, 'Реклама в интернете', 2),
(1, 'Социальные сети', 3),
(1, 'Поисковые системы', 4),
(1, 'Другое', 5),

(2, 'Поиск', 1),
(2, 'Рекомендации', 2),
(2, 'История', 3),
(2, 'Избранное', 4),
(2, 'Уведомления', 5),

(3, 'Очень доволен', 1),
(3, 'Доволен', 2),
(3, 'Нейтрально', 3),
(3, 'Не доволен', 4),
(3, 'Очень не доволен', 5),

(4, 'Ежедневно', 1),
(4, 'Несколько раз в неделю', 2),
(4, 'Раз в неделю', 3),
(4, 'Реже чем раз в неделю', 4),
(4, 'Впервые пользуюсь', 5),

(5, 'Скорость работы', 1),
(5, 'Дизайн интерфейса', 2),
(5, 'Функциональность', 3),
(5, 'Поддержка клиентов', 4),
(5, 'Документация', 5);

DELIMITER $$

DROP PROCEDURE IF EXISTS GenerateCompleteTestData$$

CREATE PROCEDURE GenerateCompleteTestData()
BEGIN
    DECLARE i INT DEFAULT 0;
    DECLARE v_session_id INT;
    DECLARE v_token VARCHAR(255);
    DECLARE v_gender ENUM('Men', 'Women', 'prefer_not_to_say');
    DECLARE v_age INT;
    DECLARE v_survey_id INT DEFAULT 1;
    DECLARE v_question_id INT;
    DECLARE v_question_type ENUM('single_choice', 'multiple_choice');
    DECLARE v_option_id INT;
    DECLARE j INT;
    DECLARE v_answers_count INT;
    DECLARE v_total_questions INT DEFAULT 5;

    DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
    BEGIN
        GET DIAGNOSTICS CONDITION 1 @sqlstate = RETURNED_SQLSTATE, @errno = MYSQL_ERRNO, @text = MESSAGE_TEXT;
        SET @full_error = CONCAT('ERROR ', @errno, ' (', @sqlstate, '): ', @text);
        SELECT @full_error AS error_message;
        ROLLBACK;
    END;

    START TRANSACTION;

    WHILE i < 1000 DO
        SET v_token = CONCAT('test_token_', FLOOR(UNIX_TIMESTAMP() * 1000 + i), '_', i);
        
        SET v_gender = ELT(FLOOR(1 + RAND() * 3), 'Men', 'Women', 'prefer_not_to_say');
        
        SET v_age = FLOOR(18 + (RAND() * 62)); -- от 18 до 80 лет

        INSERT INTO sessions (token, gender, age) 
        VALUES (v_token, v_gender, v_age);
        
        SET v_session_id = LAST_INSERT_ID();

        SET j = 1;
        WHILE j <= v_total_questions DO
            SELECT id, question_type INTO v_question_id, v_question_type 
            FROM questions 
            WHERE survey_id = v_survey_id AND question_order = j;
            
            IF v_question_id IS NOT NULL THEN
                IF v_question_type = 'single_choice' THEN
                    SELECT id INTO v_option_id 
                    FROM options 
                    WHERE question_id = v_question_id 
                    ORDER BY RAND() 
                    LIMIT 1;
                    
                    INSERT INTO answers (session_id, survey_id, question_id, option_id) 
                    VALUES (v_session_id, v_survey_id, v_question_id, v_option_id);
                    
                ELSE -- multiple_choice
                    SET v_answers_count = FLOOR(1 + RAND() * 3);
                    
                    INSERT INTO answers (session_id, survey_id, question_id, option_id)
                    SELECT v_session_id, v_survey_id, v_question_id, id
                    FROM options 
                    WHERE question_id = v_question_id 
                    ORDER BY RAND() 
                    LIMIT v_answers_count
                    ON DUPLICATE KEY UPDATE option_id = VALUES(option_id);
                    
                END IF;
            END IF;
            
            SET j = j + 1;
        END WHILE;

        SET i = i + 1;

        IF i % 100 = 0 THEN
            COMMIT;
            START TRANSACTION;
            SELECT CONCAT('Создано ', i, ' сессий...') as progress;
        END IF;
    END WHILE;

    COMMIT;
    
    SELECT CONCAT('Успешно создано ', i, ' сессий с ответами') as final_result;
END$$

DELIMITER ;

CALL GenerateCompleteTestData();

